"""Isolate crossover-speed effects; no scenario is a verified 8 Av speed limit."""
from pathlib import Path
import copy
import csv
import json
import pyarrow.parquet as pq
from finish_l_inputs import phase_motion_seconds, set_crossover_speed

ROOT = Path(__file__).resolve().parents[1]

def build():
    movements = {r['movement_id']: r for r in pq.read_table(ROOT/'data/l_research_movements.parquet').to_pylist()}
    audit = pq.read_table(ROOT/'data/l_terminal_interval_audit.parquet').to_pylist()
    rows = []
    for name in ['8av_arrive_berth1', '8av_depart_berth2']:
        checks = [r for r in audit if r['movement_id'] == name]
        allowance = min(r['available_s'] for r in checks)
        stop = 10 if 'depart' in name else 0
        def time(speed):
            phases = set_crossover_speed(movements[name],speed)['phases']
            return sum(phase_motion_seconds(p['segments']) for p in phases) + stop
        for label, speed in [('base_10mph', 4.4704), ('previous_5m_s_assumption', 5.0), ('hypothetical_15mph', 6.7056), ('hypothetical_20mph', 8.9408)]:
            required = time(speed)
            rows.append(dict(movement_id=name, scenario=label, speed_m_s=speed,
                             speed_mph=speed/0.44704, required_s=required,
                             shortest_published_interval_s=allowance,
                             shortfall_s=max(0, required-allowance),
                             verified_local_speed=False))
        low, high = 0.1, 20.0
        assert time(low) > allowance and time(high) <= allowance
        for _ in range(70):
            mid = (low+high)/2
            if time(mid) > allowance: low = mid
            else: high = mid
        rows.append(dict(movement_id=name, scenario='calculated_fit_threshold_not_a_speed_recommendation',
                         speed_m_s=high, speed_mph=high/0.44704, required_s=time(high),
                         shortest_published_interval_s=allowance, shortfall_s=0.0,
                         verified_local_speed=False))
        base = next(r for r in rows if r['movement_id']==name and r['scenario']=='base_10mph')
        assert all(abs(r['minimum_motion_and_stop_s']-base['required_s']) < 1e-8 for r in checks)
    out = ROOT/'research_8av'
    out.mkdir(exist_ok=True)
    with (out/'speed_sensitivity.csv').open('w') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    result = dict(results=rows, assumptions='Only crossover restrictions are changed. Retain storage limit 5 m/s, 155 m clearance envelope, geometry, acceleration 1 m/s2, braking 1.1 m/s2, mainline cap 20 m/s and departure next-stop allowance 10 s. No new terminal approach restriction, brake-test maneuver, conflicts or signal delays are added. Origin preparation remains before departure. Results are optimistic model comparisons, not operational permissions.')
    (out/'speed_sensitivity.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))

if __name__ == '__main__':
    build()
