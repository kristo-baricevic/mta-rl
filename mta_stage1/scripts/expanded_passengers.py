"""Expanded-network passenger demand loader and per-vehicle profile builder.

Consumes only the route partitions named by a scoped demand manifest (never
excluded records), builds chronologically sorted hourly Parquet streams for
low-memory simulation of millions of passengers, and maps approved per-vehicle
capacities and boarding/alighting rates across all 518 controlled vehicles
(25 frozen L + 493 expanded connecting-service trains).
"""
import argparse
import hashlib
import json
import math
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq

from expanded_operating import load_profiles
from journey_passengers import Journey, JourneyPassengers, Leg

ROOT = Path(__file__).resolve().parents[1]


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def load_l_passenger_settings():
    raw = json.loads((ROOT / 'configs/l_operating_assumptions.json').read_text())
    params = {r['name']: r['value'] for r in raw['parameters']}
    return {
        'capacity': int(params['capacity']),
        'boarding_rate': float(params['boarding_rate']),
        'alighting_rate': float(params['alighting_rate']),
    }


def vehicle_passenger_profiles(sim):
    """Build explicit per-vehicle capacities, rates, and partial-platform factors."""
    l_cfg = load_l_passenger_settings()
    exp_cfg = load_profiles()
    exp_classes = {
        cls: {p['name']: p['value'] for p in row['parameters']}
        for cls, row in exp_cfg['classes'].items()
    }

    capacity = {}
    boarding_rate = {}
    alighting_rate = {}

    # 25 frozen L vehicles
    for v in sorted(sim.base.initial):
        capacity[v] = int(l_cfg['capacity'])
        boarding_rate[v] = float(l_cfg['boarding_rate'])
        alighting_rate[v] = float(l_cfg['alighting_rate'])

    # 493 expanded vehicles
    for v, row in sorted(sim.initial.items()):
        params = exp_classes[row['vehicle_class']]
        capacity[v] = int(params['capacity'])
        boarding_rate[v] = float(params['boarding_rate'])
        alighting_rate[v] = float(params['alighting_rate'])

    # Partial platforms (e.g., 3 train 5-car open doors at 302 145 St)
    platform_rate_factors = {}
    for station_id, spec in exp_cfg.get('partial_platforms', {}).items():
        svc = spec['service']
        cls = exp_cfg['service_classes'][svc]
        cars = exp_classes[cls]['car_count']
        factor = float(spec['open_front_cars']) / float(cars)
        for suffix in ('N', 'S'):
            platform_rate_factors[(svc, f'{station_id}{suffix}')] = factor

    return capacity, boarding_rate, alighting_rate, platform_rate_factors


class ListJourneyStream:
    """In-memory sorted Journey stream for tests and small slices."""

    def __init__(self, journeys):
        self._items = sorted(journeys, key=lambda g: (g.arrival_s, g.id))
        self._pos = 0
        self._times = [g.arrival_s for g in self._items]
        self._cum = [0]
        for g in self._items:
            self._cum.append(self._cum[-1] + g.count)
        self.total_passengers = self._cum[-1]

    def peek_time(self):
        return self._items[self._pos].arrival_s if self._pos < len(self._items) else None

    def pop_next(self):
        item = self._items[self._pos]
        self._pos += 1
        return item

    def count_from(self, time_s):
        idx = bisect_left(self._times, time_s)
        return self.total_passengers - self._cum[idx]

    def cap_end(self, end_s):
        end_s = float(end_s)
        idx = bisect_left(self._times, end_s)
        if idx < len(self._items):
            removed = self.total_passengers - self._cum[idx]
            self._items = self._items[:idx]
            self._times = self._times[:idx]
            self._cum = self._cum[:idx + 1]
            self.total_passengers = self._cum[-1]
            return removed
        return 0


class ParquetJourneyStream:
    """Low-memory chronological streamer over sorted hourly Parquet partitions."""

    def __init__(self, stream_dirs, *, start_s=None, end_s=None):
        if isinstance(stream_dirs, (str, Path)):
            stream_dirs = [Path(stream_dirs)]
        else:
            stream_dirs = [Path(p) for p in stream_dirs]
        self._start_s = -math.inf if start_s is None else float(start_s)
        self._end_s = math.inf if end_s is None else float(end_s)
        self._partitions = []
        self._total = 0

        for sdir in stream_dirs:
            manifest = json.loads((sdir / 'stream_manifest.json').read_text())
            for part in manifest['partitions']:
                pmin, pmax = float(part['min_arrival_s']), float(part['max_arrival_s'])
                if pmax < self._start_s or pmin >= self._end_s:
                    continue
                path = sdir / part['file']
                if pmin >= self._start_s and pmax < self._end_s:
                    cnt = int(part['passengers'])
                else:
                    # Exact boundary count for partially overlapping hour partition.
                    t = pq.read_table(path, columns=['arrival_s', 'count'])
                    arr = t['arrival_s'].to_pylist()
                    cts = t['count'].to_pylist()
                    cnt = sum(c for a, c in zip(arr, cts) if self._start_s <= a < self._end_s)
                if cnt > 0:
                    self._partitions.append({
                        'path': path,
                        'min_arrival_s': pmin,
                        'max_arrival_s': pmax,
                        'passengers': cnt,
                    })
                    self._total += cnt

        self._partitions.sort(key=lambda r: (r['min_arrival_s'], str(r['path'])))
        self.total_passengers = self._total
        self._part_idx = 0
        self._buf = []
        self._buf_pos = 0
        self._leg_intern = {}
        self._walk_intern = {}
        self._fill()

    def _intern_legs(self, raw_legs):
        key = tuple((l['service'], l['origin'], l['destination'], l['intended_trip']) for l in raw_legs)
        cached = self._leg_intern.get(key)
        if cached is None:
            cached = tuple(Leg(s, o, d, tid) for s, o, d, tid in key)
            if len(self._leg_intern) < 250000:
                self._leg_intern[key] = cached
        return cached

    def _intern_walk(self, vals):
        key = tuple(float(x) for x in vals)
        cached = self._walk_intern.get(key)
        if cached is None:
            cached = key
            if len(self._walk_intern) < 50000:
                self._walk_intern[key] = cached
        return cached

    def _fill(self):
        while self._buf_pos >= len(self._buf) and self._part_idx < len(self._partitions):
            part = self._partitions[self._part_idx]
            self._part_idx += 1
            table = pq.read_table(
                part['path'],
                columns=['id', 'count', 'arrival_s', 'legs', 'walking_s', 'walking_estimate_s'],
            )
            ids = table['id'].to_pylist()
            counts = table['count'].to_pylist()
            arrivals = table['arrival_s'].to_pylist()
            legs_col = table['legs'].to_pylist()
            walks_col = table['walking_s'].to_pylist()
            ests_col = table['walking_estimate_s'].to_pylist()
            buf = []
            lo, hi = self._start_s, self._end_s
            for gid, cnt, arr, legs, ws, es in zip(ids, counts, arrivals, legs_col, walks_col, ests_col):
                if arr < lo or arr >= hi:
                    continue
                buf.append((gid, int(cnt), float(arr), legs, ws, es))
            self._buf = buf
            self._buf_pos = 0

    def peek_time(self):
        if self._buf_pos < len(self._buf):
            return self._buf[self._buf_pos][2]
        return None

    def pop_next(self):
        gid, cnt, arr, raw_legs, ws, es = self._buf[self._buf_pos]
        self._buf_pos += 1
        if self._buf_pos >= len(self._buf):
            self._buf = []
            self._fill()
        return Journey(
            gid,
            cnt,
            arr,
            self._intern_legs(raw_legs),
            self._intern_walk(ws),
            self._intern_walk(es),
        )

    def count_from(self, time_s):
        cutoff = max(self._start_s, float(time_s))
        total = 0
        for part in self._partitions:
            if part['max_arrival_s'] < cutoff:
                continue
            if part['min_arrival_s'] >= cutoff and part['max_arrival_s'] < self._end_s:
                total += part['passengers']
            else:
                t = pq.read_table(part['path'], columns=['arrival_s', 'count'])
                arr = t['arrival_s'].to_pylist()
                cts = t['count'].to_pylist()
                total += sum(c for a, c in zip(arr, cts) if cutoff <= a < self._end_s)
        return total

    def cap_end(self, end_s):
        """Restrict future arrivals and totals to [start_s, min(end_s, current_end_s))."""
        new_end = min(self._end_s, float(end_s))
        if new_end >= self._end_s:
            return 0
        old_total = self.total_passengers
        self._end_s = new_end
        if self._buf_pos < len(self._buf):
            self._buf = self._buf[:self._buf_pos] + [row for row in self._buf[self._buf_pos:] if row[2] < new_end]
        kept = []
        new_total = 0
        for part in self._partitions:
            if part['min_arrival_s'] >= new_end:
                continue
            if part['max_arrival_s'] < new_end:
                cnt = part['passengers']
            else:
                t = pq.read_table(part['path'], columns=['arrival_s', 'count'])
                arr = t['arrival_s'].to_pylist()
                cts = t['count'].to_pylist()
                cnt = sum(c for a, c in zip(arr, cts) if self._start_s <= a < new_end)
            if cnt > 0:
                kept.append(dict(part, passengers=cnt))
                new_total += cnt
        self._partitions = kept
        self._part_idx = min(self._part_idx, len(self._partitions))
        self.total_passengers = new_total
        if self._buf_pos >= len(self._buf):
            self._buf = []
            self._fill()
        return old_total - new_total


def build_sorted_stream(demand_dir, output_dir):
    """Build hourly arrival-sorted Parquet stream from a scoped demand manifest.

    Reads ONLY the destination files declared in manifest.json so excluded
    records are never mixed into the simulation stream.
    """
    demand_dir = Path(demand_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)

    manifest = json.loads((demand_dir / 'manifest.json').read_text())
    if not manifest.get('ready') or manifest.get('unassigned_passengers', 0) != 0:
        raise ValueError('Demand manifest is not ready or contains unassigned passengers')

    tz = ZoneInfo('America/New_York')
    hourly_buckets = defaultdict(list)
    total_rows = 0
    total_passengers = 0
    cols = ['id', 'count', 'arrival_s', 'legs', 'walking_s', 'walking_estimate_s']

    for item in manifest['destinations']:
        table = pq.read_table(demand_dir / item['file'], columns=cols)
        rows = table.to_pylist()
        total_rows += len(rows)
        for r in rows:
            total_passengers += int(r['count'])
            hour_key = int(r['arrival_s'] // 3600)
            hourly_buckets[hour_key].append(r)

    if total_passengers != int(manifest['requested_passengers']):
        raise ValueError(
            f"Passenger count mismatch: read {total_passengers}, manifest declared {manifest['requested_passengers']}"
        )

    partitions = []
    for idx, hour_key in enumerate(sorted(hourly_buckets)):
        rows = hourly_buckets.pop(hour_key)
        rows.sort(key=lambda r: (r['arrival_s'], r['id']))
        fname = f'hour-{idx:03d}.parquet'
        out_path = output_dir / fname
        pq.write_table(pa.Table.from_pylist(rows), out_path, compression='zstd')
        partitions.append({
            'file': fname,
            'hour_epoch': hour_key * 3600,
            'hour_local': datetime.fromtimestamp(hour_key * 3600, tz).isoformat(),
            'rows': len(rows),
            'passengers': sum(int(r['count']) for r in rows),
            'min_arrival_s': float(rows[0]['arrival_s']),
            'max_arrival_s': float(rows[-1]['arrival_s']),
            'sha256': sha256_file(out_path),
        })

    stream_manifest = {
        'source_demand_dir': str(demand_dir),
        'source_manifest_sha256': sha256_file(demand_dir / 'manifest.json'),
        'selection_rule': manifest.get('selection_rule'),
        'total_rows': total_rows,
        'total_passengers': total_passengers,
        'partitions': partitions,
    }
    (output_dir / 'stream_manifest.json').write_text(json.dumps(stream_manifest, indent=2) + '\n')
    return stream_manifest


def expanded_passenger_factory(
    source,
    *,
    start_s=None,
    end_s=None,
    compact_completed=True,
    record_timeline=False,
):
    """Return a passenger_factory(sim) compatible with RailEnvironment & PlannedEnvironment."""
    def build(sim):
        capacity, boarding_rate, alighting_rate, platform_rate_factors = vehicle_passenger_profiles(sim)
        _, _, services = sim.passenger_schedule()
        eff_start = sim.engine.now if start_s is None else max(sim.engine.now, float(start_s))
        eff_end = getattr(sim, 'end', sim.cutoff) if end_s is None else min(getattr(sim, 'end', sim.cutoff), float(end_s))
        if isinstance(source, list) and (not source or isinstance(source[0], Journey)):
            filtered = [g for g in source if eff_start <= g.arrival_s < eff_end]
            stream = ListJourneyStream(filtered)
        else:
            stream = ParquetJourneyStream(source, start_s=eff_start, end_s=eff_end)
        return JourneyPassengers(
            (),
            services,
            capacity=capacity,
            boarding_rate=boarding_rate,
            alighting_rate=alighting_rate,
            platform_rate_factors=platform_rate_factors,
            arrival_stream=stream,
            compact_completed=compact_completed,
            record_timeline=record_timeline,
        )

    return build


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--demand-dir', type=Path, required=True)
    p.add_argument('--output-dir', type=Path, required=True)
    args = p.parse_args()
    mf = build_sorted_stream(args.demand_dir, args.output_dir)
    print(json.dumps({k: v for k, v in mf.items() if k != 'partitions'}, indent=2))
    print(f"Wrote {len(mf['partitions'])} hourly partitions.")


if __name__ == '__main__':
    main()
