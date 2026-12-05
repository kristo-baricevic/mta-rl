"""Build terminal departures under the separately recorded berth approval.

A directional GTFS stop is not a requirement to move an empty train to the
opposite berth before starting its next passenger trip. A reviewed alternative
can start in the arrival berth and cross to the prescribed outbound track.
"""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import pyarrow.parquet as pq
import shapely
from expanded_connectors import ContactGraph
from expanded_movements import MovementPlanner,clear_position
from expanded_motion import time_movement
from expanded_operating import load_profiles
from build_fleet_paths import merged_intervals

ROOT=Path(__file__).resolve().parents[1]


def outside_terminal(segments,spans):
    """Ordered pieces outside the terminal must remain on the prescribed path."""
    pieces=[]
    for s in segments:
        lo,hi=sorted((s['from_m'],s['to_m']));sign=1 if s['to_m']>s['from_m'] else -1
        intervals=spans.get(s['part_id'],[])
        cuts=sorted({lo,hi}|{x for a,b in intervals for x in (a,b) if lo<x<hi},reverse=sign<0)
        for a,b in zip(cuts,cuts[1:]):
            if any(x-1e-5<=(a+b)/2<=y+1e-5 for x,y in intervals):continue
            if abs(a-b)>1e-5:pieces.append((s['part_id'],round(a,4),round(b,4)))
    return pieces


class DepartureCorridor:
    """Allow terminal choices while matching each directed mainline edge in order."""
    def __init__(self, segments, terminal):
        self.segments = segments
        self.terminal = terminal

    def boundaries(self):
        points = [(s['part_id'], round(s[k],6)) for s in self.segments for k in ('from_m','to_m')]
        points.extend((part,round(x,6)) for part,spans in self.terminal.items() for span in spans for x in span)
        return points

    def inside(self, start, end):
        lo, hi = sorted((start[1], end[1]))
        return any(a-1e-6 <= lo and hi <= b+1e-6 for a,b in self.terminal.get(start[0], ()))

    def required_edges(self, adjacency):
        offsets = defaultdict(list)
        for part,x in adjacency:
            offsets[part].append(x)
        edges = []
        for s in self.segments:
            part = s['part_id']
            a,b = round(s['from_m'],6),round(s['to_m'],6)
            points = sorted((x for x in offsets[part] if min(a,b)<=x<=max(a,b)),reverse=a>b)
            for x,y in zip(points,points[1:]):
                start,end = (part,x),(part,y)
                if not self.inside(start,end):
                    edges.append((start,end))
        return edges


def departure_variant(planner,arrival,departure,next_stop,*,train_length,margin,preparation_s,max_distance_m,corridor=None):
    if arrival['platform_id'][:-1]!=departure['platform_id'][:-1]:return None
    if not clear_position(planner.graph,arrival['part_id'],arrival['centre_m'],train_length,margin):return None
    candidates=[]
    for sign in (1,-1):
        origin=dict(arrival,direction=arrival['direction']*sign,platform_id=departure['platform_id'])
        route=planner.route(origin,next_stop,(),train_length=train_length,margin=margin,max_distance_m=max_distance_m,corridor=corridor)
        if route is not None:
            candidates.append(dict(departure_position=origin,first_leg=route,reverse_before=sign==-1,
                preparation_seconds=preparation_s,gtfs_departure_platform=departure['platform_id'],
                physical_berth_source=arrival['platform_id'],status='candidate_requires_terminal_mapping_review'))
    return min(candidates,key=lambda x:(x['first_leg']['length_m'],x['reverse_before'])) if candidates else None


def build(paths,movements,output):
    output.mkdir(parents=True,exist_ok=False)
    config=load_profiles();op={r['name']:r['value'] for r in config['operating']}
    approval_file=ROOT/'configs/expanded_physical_assumptions.json'
    approval=json.loads(approval_file.read_text()).get('terminal_departure_rule')
    approved=bool(approval and approval.get('approved_by_user') and
                  approval['rule']=='depart_from_arrival_berth_then_join_prescribed_outbound_track')
    parts=pq.read_table(ROOT/'data/all_track_parts.parquet').to_pylist()
    graph=ContactGraph({r['part_id']:shapely.from_wkb(r['wkb_native']) for r in parts})
    switches={r['part_id'] for r in parts if '_' in r['physical_route_id']}
    patterns={p.stem:json.loads(p.read_text()) for p in paths.glob('p_*.json')}
    endpoints=json.loads((movements/'endpoints.json').read_text())
    permissions=json.loads((movements/'terminal_reversal_permissions.json').read_text())
    directions=defaultdict(set)
    for p in patterns.values():
        for leg in p['chosen']['legs']:
            for s in leg['segments']:directions[s['part_id']].add(1 if s['to_m']>s['from_m'] else -1)
    results=[]
    for cls,profile in config['classes'].items():
        params={r['name']:r['value'] for r in profile['parameters']};spans=defaultdict(list)
        for r in permissions:
            if r['vehicle_class']==cls:
                for part,values in r['bidirectional_intervals'].items():spans[part].extend(values)
        planner=MovementPlanner(graph,direction_rules=directions,bidirectional_intervals=merged_intervals(spans))
        for arrival in endpoints:
            if arrival['vehicle_class']!=cls or 'arrival' not in arrival['roles']:continue
            for departure in endpoints:
                if departure['vehicle_class']!=cls or 'departure' not in departure['roles']:continue
                if arrival['point']['platform_id'][:-1]!=departure['point']['platform_id'][:-1]:continue
                for p in departure['patterns']:
                    if p['role']!='departure':continue
                    pattern=patterns[p['pattern_id']];leg=pattern['chosen']['legs'][0]
                    local=defaultdict(list)
                    for permission in permissions:
                        if permission['vehicle_class']==cls and permission['station']==arrival['point']['platform_id'][:-1]:
                            for part,values in permission['bidirectional_intervals'].items():local[part].extend(values)
                    local=merged_intervals(local)
                    row=departure_variant(planner,arrival['point'],departure['point'],pattern['chosen']['points'][1],
                        train_length=params['length'],margin=op['protection_margin'],preparation_s=op['terminal_preparation'],
                        max_distance_m=leg['length_m']+2*params['length'],corridor=DepartureCorridor(leg['segments'],local))
                    if row is not None:
                        actual=[s for phase in row['first_leg']['phases'] for s in phase['segments']]
                        if outside_terminal(actual,local)!=outside_terminal(leg['segments'],local):
                            raise AssertionError('Departure left its prescribed mainline path')
                        row['outside_terminal_path_unchanged']=True
                        if approved:row['status']='approved_research_terminal_berth'
                        row['first_leg']=time_movement(row['first_leg'],switches,params['length'],op['mainline_speed_cap'],
                            op['switch_speed_cap']*.44704,params['acceleration'],params['braking'])
                        row.update(id=f"berth:{arrival['id']}:{departure['id']}:{p['pattern_id']}",
                            from_endpoint=arrival['id'],to_endpoint=departure['id'],to_pattern=p['pattern_id'],vehicle_class=cls)
                        results.append(row)
    (output/'candidates.json').write_text(json.dumps(results,indent=2))
    report=dict(candidates=len(results),active=approved,approval=approval,changes_frozen_l=False,
        limitation='Physical execution and fixed fleet/storage validation remain required',
        source_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (movements/'endpoints.json',
            movements/'terminal_reversal_permissions.json',paths/'coverage.json',approval_file,Path(__file__))})
    (output/'manifest.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for arg in ('paths','movements','output-dir'):p.add_argument('--'+arg,required=True,type=Path)
    a=p.parse_args();build(a.paths,a.movements,a.output_dir)
