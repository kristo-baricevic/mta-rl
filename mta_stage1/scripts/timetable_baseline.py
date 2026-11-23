"""First timetable baseline: analytical timing and fixed-vehicle reuse only.

This does NOT simulate track occupancy, protection, passengers or yard conflicts.
It is a prerequisite check, never a substitute for the Stage 2 physical baseline.
"""
from pathlib import Path
from collections import defaultdict
from functools import lru_cache
import json
import hashlib
import statistics
import pyarrow.parquet as pq
from finish_l_inputs import phase_motion_seconds
from integrate_supplement import save, dump

ROOT=Path(__file__).resolve().parents[1]
FRACTIONS=(.25,.5,.75,1.0)

@lru_cache(maxsize=10000)
def travel_options(key):
    return tuple(phase_motion_seconds([dict(length_m=d,speed_cap_m_s=v*f) for d,v in key]) for f in FRACTIONS)

def follow_timetable(segments, now_s, target_arrival_s):
    """Choose slowest available positive speed that can still meet the next time."""
    times=travel_options(tuple((s['length_m'],s['speed_cap_m_s']) for s in segments))
    index=next((i for i,t in enumerate(times) if now_s+t<=target_arrival_s+1e-8),len(times)-1)
    return dict(action_fraction=FRACTIONS[index],arrival_s=now_s+times[index])

def run_trip(arrival_targets,departure_targets,legs,ready_s,dwell_s=10):
    assert len(legs)+1==len(arrival_targets)==len(departure_targets)
    departures=[max(ready_s,departure_targets[0])];arrivals=[ready_s];actions=[]
    for i,segments in enumerate(legs,1):
        final=i==len(legs)
        # Public feeds have equal arrival/departure timestamps. For intermediate
        # stops reserve the stop duration before the requested departure.
        target=arrival_targets[i] if final else min(arrival_targets[i],departure_targets[i]-dwell_s)
        step=follow_timetable(segments,departures[-1],target)
        arrivals.append(step['arrival_s']);actions.append(step['action_fraction'])
        departures.append(arrivals[-1] if final else max(departure_targets[i],arrivals[-1]+dwell_s))
    return dict(arrivals=arrivals,departures=departures,actions=actions)

def run(profile,days,berth_start=1):
    read=lambda name:pq.read_table(ROOT/'data'/f'{name}.parquet').to_pylist()
    configs=json.loads((ROOT/'configs/l_speed_profiles.json').read_text())
    params={p['name']:p['value'] for p in json.loads((ROOT/'configs/l_operating_assumptions.json').read_text())['parameters']}
    if configs[profile].get('calibration'):
        raise ValueError('Use run_calibrated_baseline.py for the calibrated physical baseline; this script preserves the historical timing-only model.')
    assert params['acceleration']==1 and params['braking']==1.1 and configs[profile]['terminal_preparation_s']==120
    config=json.loads((ROOT/'configs/l_fleet_plan.json').read_text())
    start=config['scoring_start_utc_s'];end=start+days*86400;cutoff=end+7200
    paths={p['movement_id']:p for p in pq.read_table(ROOT/'data'/configs[profile]['movements']).to_pylist()}
    patterns={p['pattern_id']:p for p in read('l_research_service_paths')}
    sections={p['section_id']:p for p in read('l_review_sections')}
    duties=read('l_november_duties')
    chosen=sorted([d for d in duties if d['departure_utc_s']<end],key=lambda d:(d['departure_utc_s'],d['instance_id']))
    links={r['next_instance']:r for r in read('l_november_vehicle_links')}
    initial={r['first_instance']:r for r in read('l_initial_positioning')}
    initial_positions={r['vehicle_id']:r for r in read('l_initial_vehicle_positions')}
    times=defaultdict(list);wanted={d['source_trip_id'] for d in chosen}
    for t in read('stop_times'):
        if t['trip_id'] in wanted:times[t['trip_id']].append(t)
    for t in times.values():t.sort(key=lambda r:r['stop_sequence'])
    # Predetermined paired-study berth sequence, NOT an availability allocator.
    arrivals={};counts=defaultdict(int)
    for d in sorted(chosen,key=lambda d:(d['arrival_utc_s'],d['instance_id'])):
        if d['destination'] in ['L01','L29']:
            arrivals[d['instance_id']]=1+(counts[d['destination']]+berth_start-1)%2
            counts[d['destination']]+=1
    states={};results=[];stops=[];positioning=[]
    def duration(name):return paths[name]['planning_seconds']
    for d in chosen:
        vehicle=d['vehicle_id'];iid=d['instance_id'];pattern=patterns[d['pattern_id']]
        before=states.get(vehicle);empty=[];berth=None
        if before:
            link=links[iid]
            assert before['instance_id']==link['previous_instance']
            rule=link['movement_rule']
            if rule=='same_terminal_berth_reverse':
                berth=before['arrival_berth'];transition=120
            else:
                if rule=='east105_position_from_assigned_berth':rule=f"east105_position_from_berth{before['arrival_berth']}"
                empty=[rule]
                transition=max(link['minimum_transition_s'],duration(rule)+(120 if d['origin']=='L29' else 0))
                if d['origin']=='L29':berth=1
            ready=before['actual_arrival_utc_s']+transition
            previous=before['actual_arrival_utc_s']
        else:
            first=initial[iid];empty=list(first['prescribed_movement_ids'])
            transition=sum(duration(m) for m in empty)+first['terminal_preparation_required_s']
            previous=config['initial_setup_utc_s'];ready=previous+transition
            location=initial_positions[vehicle]['location']
            if d['origin']=='L29':
                berth=int(location[-1]) if location.startswith('canarsie_berth') else (2 if empty and empty[-1].startswith('putin_') else 1)
        rows=times[d['source_trip_id']];epoch=d['service_epoch_utc_s']
        legs=[[dict(length_m=sections[s]['length_m'],speed_cap_m_s=sections[s]['speed_cap_m_s'])] for s in pattern['normal_section_ids']]
        arrival_berth=arrivals.get(iid)
        if pattern['departure_movement_choices']:
            assert berth in [1,2]
            name=pattern['departure_movement_choices'][berth-1]
            legs[0]=paths[name]['phases'][0]['segments']
        if pattern['arrival_movement_choices']:
            name=pattern['arrival_movement_choices'][arrival_berth-1]
            legs[-1]=paths[name]['phases'][0]['segments']
        result=run_trip([epoch+r['arrival_s'] for r in rows],[epoch+r['departure_s'] for r in rows],legs,ready,params['minimum_station_stop'])
        actual_arrival=result['arrivals'][-1];actual_departure=result['departures'][0]
        scored=start<=d['departure_utc_s']<end
        record=dict(instance_id=iid,vehicle_id=vehicle,source_trip_id=d['source_trip_id'],
                    origin=d['origin'],destination=d['destination'],departure_berth=berth,arrival_berth=arrival_berth,
                    requested_departure_utc_s=d['departure_utc_s'],requested_arrival_utc_s=d['arrival_utc_s'],
                    actual_departure_utc_s=actual_departure,actual_arrival_utc_s=actual_arrival,
                    departure_delay_s=actual_departure-d['departure_utc_s'],arrival_delay_s=max(0,actual_arrival-d['arrival_utc_s']),
                    scored=scored,completed_by_horizon=actual_arrival<=end,completed_by_finish=actual_arrival<=cutoff)
        assert actual_departure>=d['departure_utc_s'] and actual_departure>=ready
        if before:assert actual_departure>=before['actual_arrival_utc_s']+transition
        states[vehicle]=record;results.append(record)
        positioning.append(dict(instance_id=iid,vehicle_id=vehicle,movement_ids=empty,
                                previous_arrival_or_setup_s=previous,transition_allowance_s=transition,ready_s=ready,
                                physical_movement_executed=False))
        for i,r in enumerate(rows):
            stops.append(dict(instance_id=iid,vehicle_id=vehicle,stop_id=r['stop_id'],stop_sequence=r['stop_sequence'],
                              requested_arrival_s=epoch+r['arrival_s'],requested_departure_s=epoch+r['departure_s'],
                              arrival_s=result['arrivals'][i],departure_s=result['departures'][i],
                              action_fraction_to_next=result['actions'][i] if i<len(result['actions']) else None))
    scored=[r for r in results if r['scored']];completed=[r for r in scored if r['completed_by_finish']]
    summary=dict(profile=profile,days=days,berth_sequence_start=berth_start,
        evidence_level='analytical_timing_only_not_physical_simulation',physical_simulator_verified=False,
        requested_trips=len(scored),warmup_and_carry_in_trips=len(results)-len(scored),fleet_size=config['fleet_size'],
        vehicles_with_selected_duties=len(states),completed_by_horizon=sum(r['completed_by_horizon'] for r in scored),
        completed_by_two_hour_finish=len(completed),unfinished_at_finish=len(scored)-len(completed),
        arrivals_within_five_minutes_by_finish=sum(r['arrival_delay_s']<=300 for r in completed),
        mean_completed_arrival_delay_s=statistics.mean(r['arrival_delay_s'] for r in completed) if completed else None,
        max_completed_arrival_delay_s=max((r['arrival_delay_s'] for r in completed),default=None),
        departures_delayed_over_1s=sum(r['departure_delay_s']>1 for r in scored),
        no_early_departures=True,delay_carried_between_trips=True,
        assumptions='Fixed offline fleet; same paired alternating berth assignments; analytical travel with four speed fractions; 10 s intermediate stops; 120 s terminal preparation counted once. Existing empty-movement allowances retained, bounded below by profile travel times. Initial positioning is a time allowance from setup, NOT an executed movement.',
        excluded='Train conflicts, berth/yard capacity, full train footprints, signal/CBTC approach profiles, brake-test movement details, gradients, passengers and disruptions. No physical feasibility or operational performance claim.',
        horizon_rule='Score requested departures in the wall-clock horizon, including after-midnight service-date carry-in. No new departures after horizon; report completions through a two-hour finish. Analytical results after cutoff are retained for diagnosis only.')
    out=ROOT/'baseline_results'/f'{profile}_{days}day_berth{berth_start}';out.mkdir(parents=True,exist_ok=True)
    save(out,'trips',results,True);save(out,'stops',stops);save(out,'positioning_allowances',positioning)
    inputs=['l_november_duties.parquet','l_november_vehicle_links.parquet','l_initial_positioning.parquet','l_initial_vehicle_positions.parquet','l_research_service_paths.parquet','l_review_sections.parquet','stop_times.parquet',configs[profile]['movements']]
    provenance={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [*[ROOT/'data'/n for n in inputs],ROOT/'configs/l_speed_profiles.json',ROOT/'configs/l_operating_assumptions.json',ROOT/'configs/l_fleet_plan.json',Path(__file__),ROOT/'scripts/finish_l_inputs.py']}
    dump(out/'inputs_sha256.json',provenance);dump(out/'summary.json',summary)
    return summary

if __name__=='__main__':
    summaries=[run(profile,1,berth) for berth in [1,2] for profile in ['base_10mph','comparison_15mph']]
    dump(ROOT/'baseline_results/summary.json',summaries)
    print(json.dumps(summaries,indent=2))
