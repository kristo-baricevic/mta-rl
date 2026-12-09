"""Fast static audit of an expanded setup directory for routing/turnaround landmines.

Checks every empty movement and terminal turnaround actually used in the fleet
plan (takes ~3-5s) before running multi-hour physical simulations:
  1. Counterflow empty segments on mainline tracks outside observed revenue spans.
  2. Terminal turnarounds entering storage yard tracks or overlapping storage slots.
  3. Empty moves using reversible middle express tracks.
  4. Storage failures / missing final storage.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_revenue_spans(services_dir: Path) -> dict[str, dict[int, list[tuple[float, float]]]]:
    """Return {part_id: {sign: [(lo, hi), ...]}} merged from all revenue service legs."""
    raw: dict[str, dict[int, list[tuple[float, float]]]] = defaultdict(lambda: defaultdict(list))
    for p in sorted(services_dir.glob("p_*.json")):
        rec = json.loads(p.read_text())
        for leg in rec["chosen"]["legs"]:
            for s in leg["segments"]:
                lo, hi = sorted((float(s["from_m"]), float(s["to_m"])))
                if hi - lo <= 1e-6:
                    continue
                sgn = 1 if s["to_m"] > s["from_m"] else -1
                raw[s["part_id"]][sgn].append((lo, hi))
    merged: dict[str, dict[int, list[tuple[float, float]]]] = {}
    for pid, by_sgn in raw.items():
        merged[pid] = {}
        for sgn, spans in by_sgn.items():
            out: list[list[float]] = []
            for a, b in sorted(spans):
                if out and a <= out[-1][1] + 1.0:
                    out[-1][1] = max(out[-1][1], b)
                else:
                    out.append([a, b])
            merged[pid][sgn] = [(a, b) for a, b in out]
    return merged


def _uncovered_length(lo: float, hi: float, spans: list[tuple[float, float]]) -> float:
    """Length of [lo, hi] not covered by any interval in spans."""
    cur = lo
    uncovered = 0.0
    for a, b in spans:
        if b <= cur:
            continue
        if a >= hi:
            break
        if a > cur:
            uncovered += a - cur
        cur = max(cur, b)
    if cur < hi:
        uncovered += hi - cur
    return uncovered


def _load_used_movement_ids(setup_dir: Path) -> tuple[set[str], dict[str, str]]:
    """Return (used_empty_ids, sample_context_by_id) from fleet_plan + storage."""
    used: set[str] = set()
    ctx: dict[str, str] = {}
    fp = json.loads((setup_dir / "fleet/fleet_plan.json").read_text())
    for a in fp["assignments"]:
        mid = a.get("movement_id")
        if mid and not mid.startswith(("berth:", "turn:")):
            used.add(mid)
            ctx.setdefault(mid, f"{a['vehicle_id']} -> {a['trip_id']}")
    bt = json.loads((setup_dir / "storage/between_trips.json").read_text())
    for r in bt:
        for k in ("movement_id", "entry_id", "exit_id"):
            mid = r.get(k)
            if mid and not mid.startswith(("berth:", "turn:")):
                used.add(mid)
                ctx.setdefault(mid, f"{r['vehicle_id']} {r['mode']} -> {r['next_trip_id']}")
    fs = json.loads((setup_dir / "storage/final_storage.json").read_text())
    for r in fs:
        mid = r.get("movement_id")
        if mid:
            used.add(mid)
            ctx.setdefault(mid, f"{r['vehicle_id']} final_storage")
    return used, ctx


def audit_setup(setup_dir: Path, services_dir: Path | None = None) -> dict:
    services_dir = services_dir or (ROOT.parent / "runs/expanded_fleet_20261203/direction_corrected_services")
    rev_spans = _load_revenue_spans(services_dir)
    areas = json.loads((ROOT / "configs/expanded_storage_areas.json").read_text())["areas"]
    yard_prefixes = tuple(pr for a in areas for pr in a.get("prefixes", ()))

    # 1. Storage report check
    rep = json.loads((setup_dir / "storage/report.json").read_text())
    storage_issues = []
    if rep.get("occupied_storage_failures", 0) != 0:
        storage_issues.append(f"occupied_storage_failures={rep['occupied_storage_failures']}")
    if rep.get("final_counts", {}).get("storage") != rep.get("fleet_size"):
        storage_issues.append(f"final_storage={rep.get('final_counts')} != fleet_size={rep.get('fleet_size')}")

    # 2. Terminal turnaround check
    slots = json.loads((setup_dir / "movements/storage_positions.json").read_text())
    slots_by_part: dict[str, list[tuple[float, float, str]]] = defaultdict(list)
    for s in slots:
        slots_by_part[s["part_id"]].append((s["protected_from_m"], s["protected_to_m"], s["area"]))

    tm = json.loads((setup_dir / "movements/terminal_movements.json").read_text())
    turnaround_yard_hits = []
    turnaround_slot_hits = []
    for m in tm:
        y_parts = sorted({s["part_id"] for ph in m["phases"] for s in ph["segments"] if s["part_id"].startswith(yard_prefixes)})
        if y_parts:
            turnaround_yard_hits.append(dict(station=m["station"], cls=m["vehicle_class"], id=m["id"], yard_parts=y_parts))
        for ph in m["phases"]:
            rev = ph.get("reversal_position")
            if rev:
                for lo, hi, area in slots_by_part.get(rev["part_id"], ()):
                    if lo - 1.0 <= rev["centre_m"] <= hi + 1.0:
                        turnaround_slot_hits.append(dict(station=m["station"], id=m["id"], part=rev["part_id"], m=rev["centre_m"], area=area))

    # 3. Empty movements audit (only movements actually used in fleet_plan / storage)
    used_ids, ctx = _load_used_movement_ids(setup_dir)
    # Build terminal bidirectional intervals so short terminal throat moves aren't flagged
    perms = json.loads((setup_dir / "movements/terminal_reversal_permissions.json").read_text())
    term_bi: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for row in perms:
        for pid, spans in row.get("bidirectional_intervals", {}).items():
            for a, b in spans:
                term_bi[pid].append((float(a), float(b)))
    term_bi_merged: dict[str, list[tuple[float, float]]] = {}
    for pid, spans in term_bi.items():
        out: list[list[float]] = []
        for a, b in sorted(spans):
            if out and a <= out[-1][1] + 1.0:
                out[-1][1] = max(out[-1][1], b)
            else:
                out.append([a, b])
        term_bi_merged[pid] = [(a, b) for a, b in out]

    counterflow_hits: dict[tuple[str, int], dict] = {}
    rev_middle_hits: dict[str, int] = defaultdict(int)
    reversible_middles = {"IRT-P-M::part0", "IRT-J-M::part0", "IRT-W-M::part0", "IRT-F-M::part0", "BMT-J-3/4::part0", "IND-B-3/4::part0"}

    for p in sorted((setup_dir / "empty_paths").glob("*.json")):
        if p.name == "manifest.json":
            continue
        for m in json.loads(p.read_text()):
            mid = m["id"]
            if mid not in used_ids:
                continue
            for ph in m["phases"]:
                for s in ph["segments"]:
                    pid = s["part_id"]
                    lo, hi = sorted((float(s["from_m"]), float(s["to_m"])))
                    seg_len = hi - lo
                    if seg_len < 50.0:
                        continue
                    sgn = 1 if s["to_m"] > s["from_m"] else -1
                    if pid in reversible_middles and seg_len >= 200.0:
                        rev_middle_hits[pid] += 1
                    # Check if this part has opposing revenue traffic, and this segment is NOT
                    # covered by same-direction revenue service OR terminal bidirectional intervals
                    if pid in rev_spans and (-sgn) in rev_spans[pid]:
                        same_spans = rev_spans[pid].get(sgn, [])
                        # How much of [lo, hi] is outside same-direction revenue service?
                        uncov_rev = _uncovered_length(lo, hi, same_spans)
                        if uncov_rev >= 200.0:
                            # Also check if covered by terminal bidirectional interval
                            uncov_term = _uncovered_length(lo, hi, same_spans + term_bi_merged.get(pid, []))
                            key = (pid, sgn)
                            entry = counterflow_hits.setdefault(
                                key,
                                dict(part_id=pid, sign=sgn, count=0, max_uncov_rev_m=0.0, max_uncov_nonterm_m=0.0, sample_id=mid, sample_ctx=ctx.get(mid, "")),
                            )
                            entry["count"] += 1
                            if uncov_rev > entry["max_uncov_rev_m"]:
                                entry["max_uncov_rev_m"] = round(uncov_rev, 1)
                                entry["sample_id"] = mid
                                entry["sample_ctx"] = ctx.get(mid, "")
                            if uncov_term > entry["max_uncov_nonterm_m"]:
                                entry["max_uncov_nonterm_m"] = round(uncov_term, 1)

    return dict(
        storage_issues=storage_issues,
        turnaround_yard_hits=turnaround_yard_hits,
        turnaround_slot_hits=turnaround_slot_hits,
        counterflow_outside_revenue=sorted(counterflow_hits.values(), key=lambda r: -r["max_uncov_rev_m"]),
        reversible_middle_usage=dict(sorted(rev_middle_hits.items())),
        used_empty_movements=len(used_ids),
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("setup_dir", type=Path)
    args = ap.parse_args()
    res = audit_setup(args.setup_dir)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
