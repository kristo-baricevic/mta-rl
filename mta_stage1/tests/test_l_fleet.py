from pathlib import Path
from collections import defaultdict
import sys,json,math
import shapely
import pyarrow.parquet as pq
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from finish_l_inputs import phase_motion_seconds
FT=1200/3937
def read(name):return pq.read_table(ROOT/'data'/f'{name}.parquet').to_pylist()

def test_continuous_motion_time_is_not_restarted_at_piece_boundaries():
    one=[dict(length_m=1000,speed_cap_m_s=20)]
    split=[dict(length_m=500,speed_cap_m_s=20)]*2
    assert math.isclose(phase_motion_seconds(one),phase_motion_seconds(split))
    assert phase_motion_seconds([dict(length_m=1000,speed_cap_m_s=5)])>phase_motion_seconds(one)

def test_movement_coordinates_join_and_stay_inside_source_parts():
    parts={r['part_id']:shapely.force_2d(shapely.from_wkb(r['wkb_native'])) for r in read('l_track_parts')}
    for r in read('l_research_movements'):
        assert r['allowed_in_L_research_model'] and not r['verified_NYCT_permission']
        for phase in r['phases']:
            for s in phase['segments']:
                assert 0<=min(s['from_m'],s['to_m'])<=max(s['from_m'],s['to_m'])<=parts[s['part_id']].length*FT+1e-7
                assert s['speed_cap_m_s'] in [4.4704,5,20]
            for a,b in zip(phase['segments'],phase['segments'][1:]):
                assert parts[a['part_id']].interpolate(a['to_m']/FT).distance(parts[b['part_id']].interpolate(b['from_m']/FT))*FT<=.25

def test_terminal_berth_variants_replace_sections_and_share_stop_position():
    paths={r['movement_id']:r for r in read('l_research_movements')}
    for station in ['8av','canarsie']:
        for berth in [1,2]:
            arrival=paths[f'{station}_arrive_berth{berth}']['phases'][-1]['segments'][-1]
            departure=paths[f'{station}_depart_berth{berth}']['phases'][0]['segments'][0]
            assert arrival['part_id']==departure['part_id']
            assert abs(arrival['to_m']-departure['from_m'])<1e-7
    service=read('l_research_service_paths')
    assert len(service)==5 and sorted(len(r['normal_platform_ids']) for r in service)==[14,14,23,24,24]
    assert all(r['departure_replaces_first_mainline_section'] for r in service if r['departure_movement_choices'])

def test_fleet_preserves_every_requested_trip_and_has_no_double_booking():
    duties=read('l_november_duties');original=[r for r in read('trip_instances_28day') if r['service']=='L']
    assert {r['instance_id'] for r in duties if r['phase']=='evaluation'}=={r['instance_id'] for r in original}
    assert len(duties)==len({r['instance_id'] for r in duties})
    assert sum(r['phase']=='warmup' for r in duties)==446
    groups=defaultdict(list)
    for r in duties:groups[r['vehicle_id']].append(r)
    assert len(groups)==25
    for rows in groups.values():
        rows.sort(key=lambda r:r['departure_utc_s'])
        assert all(a['arrival_utc_s']<=b['departure_utc_s'] for a,b in zip(rows,rows[1:]))
    assert {r['vehicle_id'] for r in read('l_initial_vehicle_positions')}==set(groups)

def test_positioning_has_time_and_East105_never_spawns_a_vehicle():
    paths={r['movement_id']:r for r in read('l_research_movements')}
    duties={r['instance_id']:r for r in read('l_november_duties')}
    linked={}
    for r in read('l_november_vehicle_links'):
        assert r['previous_instance'] in duties and r['next_instance'] in duties
        assert duties[r['previous_instance']]['vehicle_id']==duties[r['next_instance']]['vehicle_id']==r['vehicle_id']
        assert r['available_s']>=r['minimum_transition_s']
        if r['movement_rule'] in paths:assert r['minimum_transition_s']>=paths[r['movement_rule']]['planning_seconds']
        linked[r['next_instance']]=r
    initial={r['first_instance']:r for r in read('l_initial_positioning')}
    for duty in duties.values():
        if duty['origin']!='L28':continue
        if duty['instance_id'] in linked:
            assert linked[duty['instance_id']]['movement_rule'] in ['east105_position_from_assigned_berth','myrtle_to_east105']
        else:
            moves=initial[duty['instance_id']]['prescribed_movement_ids']
            assert moves and ('east105' in moves[-1])

def test_initial_positions_fit_and_do_not_overlap():
    initial=read('l_initial_vehicle_positions');parts={r['part_id']:r for r in read('l_track_parts')}
    assert len(initial)==25
    for i,a in enumerate(initial):
        assert a['centre_m']-77.5>=0 and a['centre_m']+77.5<=parts[a['part_id']]['length_m']
        for b in initial[i+1:]:
            if a['part_id']==b['part_id']:assert abs(a['centre_m']-b['centre_m'])>=180
    assert len(read('l_research_yard_berths'))==20

def test_known_terminal_timing_limits_are_not_hidden_by_completion():
    s=json.loads((ROOT/'data/l_completion.json').read_text())
    assert s['L_operating_input_definition_complete']
    assert s['terminal_variant_interval_failures']>0
    assert not s['L_simulator_verified'] and not s['simulation_ready'] and not s['full_Stage1_complete']
    assert not s['completion_checks']['all_terminal_variants_fit_published_intervals']


def test_fleet_prefers_recent_arrival_without_changing_origin_priority():
    from finish_l_inputs import fleet_preference
    old={'end':'L29','time':1000,'vehicle_index':0}
    recent={'end':'L29','time':1800,'vehicle_index':1}
    other={'end':'L17','time':1900,'vehicle_index':2}
    assert min([old,recent,other],key=lambda v:fleet_preference(v,'L29'))==recent

def test_eight_av_reuses_oldest_ready_train_instead_of_leaving_it_for_hours():
    from finish_l_inputs import fleet_preference
    old={'end':'L01','time':1000,'vehicle_index':0}
    recent={'end':'L01','time':1800,'vehicle_index':1}
    assert min([recent,old],key=lambda v:fleet_preference(v,'L01'))==old

def test_eight_av_fixed_assignment_has_no_hour_long_platform_layovers():
    links=read('l_november_vehicle_links')
    eight_av=[r for r in links if r['from_station']==r['to_station']=='L01']
    assert eight_av
    assert max(r['available_s'] for r in eight_av)<=30*60
