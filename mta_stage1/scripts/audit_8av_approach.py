"""Diagnose existing approach inputs; all sensitivity changes stay in memory."""
from pathlib import Path
import copy,hashlib,json,math,zipfile,csv,io
import numpy as np
import shapely
from shapely.ops import substring
import pyarrow.parquet as pq
from physical_core import Motion,Route
from run_physical_baseline import LBaseline

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'approach_audit';FT=1200/3937

def numerical_time(segments,a=1.,b=1.1,step=.025):
    """Independent distance-grid integration, not Motion's segment-time formula."""
    x=[0.];limits=[segments[0]['speed_cap_m_s']];cursor=0.
    for s in segments:
        limits[-1]=min(limits[-1],s['speed_cap_m_s'])
        n=max(1,math.ceil(s['length_m']/step))
        x.extend((cursor+np.linspace(0,s['length_m'],n+1)[1:]).tolist())
        limits.extend([s['speed_cap_m_s']]*n);cursor+=s['length_m']
    x=np.array(x);v=np.array(limits);dx=np.diff(x);v[0]=v[-1]=0
    for i,d in enumerate(dx):v[i+1]=min(v[i+1],math.sqrt(v[i]**2+2*a*d))
    for i in range(len(dx)-1,-1,-1):v[i]=min(v[i],math.sqrt(v[i+1]**2+2*b*dx[i]))
    return float(np.sum(2*dx/(v[:-1]+v[1:])))

def repad(segments,half_length,speed=4.4704):
    cursor=0.;connector=None
    for s in segments:
        if 'Q13' in s['part_id']:connector=(cursor,cursor+s['length_m'])
        cursor+=s['length_m']
    assert connector is not None
    lo,hi=connector[0]-half_length,connector[1]+half_length
    cursor=0.;result=[]
    for s in segments:
        end=cursor+s['length_m'];cuts=sorted({cursor,end}|{p for p in [lo,hi] if cursor<p<end})
        for a,b in zip(cuts,cuts[1:]):
            sign=1 if s['to_m']>s['from_m'] else -1
            r=dict(s,from_m=s['from_m']+sign*(a-cursor),to_m=s['from_m']+sign*(b-cursor),length_m=b-a,
                speed_cap_m_s=speed if lo<=(a+b)/2<=hi else 20.)
            result.append(r)
        cursor=end
    return result

def main():
    # Two hand-solvable checks for the independent integrator: accelerate 10 s,
    # brake 10 s over 100 m; splitting the same straight track must not add a stop.
    test=[dict(length_m=100.,speed_cap_m_s=10.)]
    assert abs(numerical_time(test,1,1)-20)<1e-6
    assert abs(numerical_time([dict(length_m=50.,speed_cap_m_s=10.)]*2,1,1)-20)<1e-6
    hashes=json.loads((ROOT/'physical_results/base_10mph_24h/inputs_sha256.json').read_text())
    assert all(hashlib.sha256((ROOT/n).read_bytes()).hexdigest()==h for n,h in hashes.items())
    sim=LBaseline();segments=sim.paths['8av_arrive_berth1']['phases'][0]['segments'];motion=Motion(segments)
    rows=[];cursor=0.
    for s in segments:
        start=motion.time_at(cursor);cursor+=s['length_m'];end=motion.time_at(cursor)
        raw_length=substring(sim.geometry[s['part_id']],s['from_m']/FT,s['to_m']/FT).length*FT
        assert abs(raw_length-s['length_m'])<1e-6
        rows.append(dict(part_id=s['part_id'],from_m=s['from_m'],to_m=s['to_m'],distance_m=s['length_m'],
            independently_measured_native_geometry_m=raw_length,speed_cap_m_s=s['speed_cap_m_s'],
            time_s=end-start,start_speed_m_s=motion.at(start)[1],end_speed_m_s=motion.at(end)[1]))
    numeric={str(step):numerical_time(segments,step=step) for step in [.1,.025]}
    assert abs(numeric['0.025']-motion.duration)<.002
    cases=[]
    def case(name,s,a=1.,b=1.1):
        cases.append(dict(case=name,time_s=Motion(s,a,b).duration,acceleration_m_s2=a,braking_m_s2=b))
    case('current_10mph_155m_envelope',segments)
    case('150m_envelope_same_speed',repad(segments,75))
    case('no_whole_train_envelope_DIAGNOSTIC_NOT_VALID_FOR_FULL_TRAIN',repad(segments,0))
    for a,b in [(.8,.8),(1.2,1.3),(2.,2.)]:case(f'acceleration_{a}_braking_{b}',segments,a,b)
    for mph in [15,20]:case(f'hypothetical_{mph}mph_not_verified',repad(segments,77.5,mph*.44704))
    positions=[]
    for sid in ['L01N','L01S','L02N','L02S']:positions.append(sim.platforms[sid])
    shift6=(sim.platforms['L02N']['length_m']-150)/2;shift8=(sim.platforms['L01S']['length_m']-150)/2
    for sign,label in [(1,'shortest_within_assumed_platforms'),(-1,'longest_within_assumed_platforms')]:
        s=copy.deepcopy(segments)
        s[0]['from_m']-=sign*shift6;s[0]['length_m']-=sign*shift6
        s[-1]['to_m']+=sign*shift8;s[-1]['length_m']-=sign*shift8
        case(label,s)
    route=Route(segments,sim.engine.p)
    locks=[dict(resource=list(r),release_distance_m=span[1],release_s=motion.time_at(span[1]))
        for r,span in sorted(route.spans.items()) if r[0]=='switch']
    connector_end=sum(s['length_m'] for s in segments[:3])
    connector_clear=motion.time_at(connector_end+sim.engine.p.length/2)
    c11=sim.geometry['BMT-Q-Q11A_Q11B_s115::part0'];c13=sim.geometry['BMT-Q-Q13B_Q13A_s115::part0']
    intersection=c11.intersection(c13)
    fast_in=sim.paths['8av_arrive_berth2']['phases'][0]['segments']
    cross_out=sim.paths['8av_depart_berth2']['phases'][0]['segments']
    outgoing_route=Route(cross_out,sim.engine.p);outgoing_motion=Motion(cross_out)
    shared=Route(fast_in,sim.engine.p).resources & outgoing_route.resources
    clearance=max(outgoing_motion.time_at(outgoing_route.spans[r][1]) for r in shared if r in outgoing_route.spans)
    fastest_cycle=Motion(fast_in).duration+120+clearance
    # Inspect exact raw feed rows underlying the first arrival/departure in the demonstration.
    busy=json.loads((ROOT/'terminal_demonstration/busy_sequence.json').read_text())
    ids={r['instance_id'].split('|',1)[1] for r in busy['rows'][:2]}
    z=zipfile.ZipFile('/Users/kristo/Repos/MTA_RL/research_evidence/regular_gtfs.zip')
    with z.open('stop_times.txt') as f:
        raw=[r for r in csv.DictReader(io.TextIOWrapper(f)) if r['trip_id'] in ids and r['stop_id'] in ['L01N','L01S','L02N','L02S']]
    result=dict(profile='base_10mph',production_inputs_changed=False,
        geometry=dict(crossing_distance_m=cursor,straight_distance_m=sim.paths['8av_arrive_berth2']['length_m'],
            conversion_m_per_native_survey_foot=FT,segments=rows,platform_positions=positions),
        motion=dict(analytical_s=motion.duration,independent_distance_grid_s=numeric,
            independent_hand_calculation_tests=2,acceleration_m_s2=1.,braking_m_s2=1.1,
            infinite_acceleration_and_braking_lower_bound_s=sum(s['length_m']/s['speed_cap_m_s'] for s in segments),
            slow_distance_m=sum(s['length_m'] for s in segments if s['speed_cap_m_s']==4.4704),
            slow_time_s=sum(r['time_s'] for r in rows if r['speed_cap_m_s']==4.4704)),
        sensitivities=cases,
        conflict=dict(source_connector_centerlines_intersect=not intersection.is_empty,
            generic_reserved_zone_m=sim.rules['switch_conflict_groups']['8av_throat']['mainline_intervals_m'],
            incoming_lock_releases=locks,whole_train_clear_of_connector_s=connector_clear,
            request_s_after_incoming_start=60.,granted_s_after_incoming_start=max(r['release_s'] for r in locks),
            wait_due_to_current_reservations_s=max(r['release_s'] for r in locks)-60,
            extra_hold_after_rear_leaves_connector_s=max(r['release_s'] for r in locks)-connector_clear,
            caveat='Physical connector intersection supports a shared-path conflict; these are research reservation bounds, not verified interlocking release or simultaneous movement permissions.'),
        platform2_only_model_bound=dict(incoming_min_motion_s=Motion(fast_in).duration,preparation_s=120,
            outgoing_clearance_before_next_incoming_s=clearance,minimum_arrival_to_arrival_s=fastest_cycle,
            maximum_steady_arrivals_per_hour=3600/fastest_cycle,
            scope='Bound for repeated use of platform 2 with current exclusive terminal-path admission and no additional reberthing path; not a real-world capacity estimate.'),
        source_stop_times=raw,
        provenance=dict(baseline_files_checked=len(hashes),baseline_hashes=hashes,
            script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()))
    assert all(hashlib.sha256((ROOT/n).read_bytes()).hexdigest()==h for n,h in hashes.items())
    OUT.mkdir(exist_ok=True);(OUT/'audit.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ['geometry','provenance']},indent=2))

if __name__=='__main__':main()
