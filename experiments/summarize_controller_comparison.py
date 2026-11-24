from pathlib import Path
from collections import Counter
import json,statistics
import pyarrow.parquet as pq
ROOT=Path(__file__).resolve().parents[1]
FOLDERS={m:ROOT/'mta_stage1/physical_results'/f'controller_comparison_{m}_24h' for m in ['timetable','maximum_speed']}
def read(m,n):return json.loads((FOLDERS[m]/n).read_text())
def rows(m,n):return pq.read_table(FOLDERS[m]/(n+'.parquet')).to_pylist()
def main():
    assert read('timetable','inputs_sha256.json')==read('maximum_speed','inputs_sha256.json')
    assert read('timetable','resolved_movements.json')==read('maximum_speed','resolved_movements.json')
    assert rows('timetable','resolved_duties')==rows('maximum_speed','resolved_duties')
    a={r['instance_id']:r for r in rows('timetable','trips')};b={r['instance_id']:r for r in rows('maximum_speed','trips')};assert a.keys()==b.keys()
    trip_changes=[dict(instance_id=k,arrival_change_s=b[k]['arrival_delay_s']-v['arrival_delay_s'],first_departure_change_s=b[k]['departure_s']-v['departure_s']) for k,v in a.items()]
    old={(r['instance_id'],r['leg']):r for r in rows('timetable','comparison_legs')};new={(r['instance_id'],r['leg']):r for r in rows('maximum_speed','comparison_legs')};assert old.keys()==new.keys()
    speeds={m:{r['label']:r for r in read(m,'speed_decisions.json')} for m in FOLDERS}
    common=speeds['timetable'].keys() & speeds['maximum_speed'].keys()
    differences=[k for k in sorted(common) if speeds['timetable'][k]['chosen_cap_m_s']!=speeds['maximum_speed'][k]['chosen_cap_m_s']]
    assert all(v['chosen_cap_m_s']==v['track_cap_m_s'] for v in speeds['maximum_speed'].values())
    examples=[]
    for key in old:
        x,y=old[key],new[key];label=f'service:{key[0]}:{key[1]}'
        if label in differences and abs(x['departure_s']-y['departure_s'])<1e-6 and x['arrival_s']-y['arrival_s']>10:
            nxt=(key[0],key[1]+1)
            examples.append(dict(timetable=x,maximum_speed=y,chosen_caps_m_s=[speeds[m][label]['chosen_cap_m_s'] for m in FOLDERS],
                next_departures_s=None if nxt not in old else [old[nxt]['departure_s'],new[nxt]['departure_s']]))
    examples=sorted(examples,key=lambda r:r['timetable']['departure_s'])[:8]
    changes=[dict(key=list(k),arrival_change_s=new[k]['arrival_s']-v['arrival_s'],departure_change_s=new[k]['departure_s']-v['departure_s']) for k,v in old.items()]
    result=dict(metrics={m:read(m,'comparison_metrics.json') for m in FOLDERS},same_inputs_paths_and_duties=True,
        scored_rolling_sections=len(common),sections_with_different_speed_cap=len(differences),
        final_arrivals_improved_over_1s=sum(r['arrival_change_s'] < -1 for r in trip_changes),final_arrivals_worsened_over_1s=sum(r['arrival_change_s']>1 for r in trip_changes),
        max_final_lateness_difference_s=max(abs(r['arrival_change_s']) for r in trip_changes),
        max_station_departure_difference_s=max(abs(r['departure_change_s']) for r in changes),
        first_departures_changed_over_1s=sum(abs(r['first_departure_change_s'])>1 for r in trip_changes),
        stop_arrival_times_changed_over_1s=sum(abs(r['arrival_change_s'])>1 for r in changes),stop_departure_times_changed_over_1s=sum(abs(r['departure_change_s'])>1 for r in changes),
        examples=examples,trip_changes=trip_changes,
        audits={m:read(m,'summary.json')['audit'] for m in FOLDERS},
        definitions='Travel time is elapsed station-to-station time including any stops behind other trains. Station waiting includes minimum stops and holding. No energy or passenger outcomes were measured.')
    out=ROOT/'experiments/controller_comparison.json';out.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ['examples','trip_changes','audits']},indent=2))
if __name__=='__main__':main()
