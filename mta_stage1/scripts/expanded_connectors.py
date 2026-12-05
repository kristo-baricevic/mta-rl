"""Find continuous GIS paths for review, without granting movement permission.

Only exact endpoint contacts connect geometry parts. An interior crossing never
does. Source Z equality is checked but is not proof of an operating track level.
Mainline paths must maintain forward direction at each contact. Terminal reverse
movements need separately prescribed paths and room for the whole train.
"""
import argparse,heapq,json,math,hashlib
from collections import defaultdict
from pathlib import Path
import shapely
import pyarrow.parquet as pq
from expanded_paths import endpoint_connections


class ContactGraph:
    def __init__(self,parts,unit_m=1200/3937):
        self.parts=parts;self.unit_m=unit_m;self.adj=defaultdict(list)
        self.cuts={p:{0.,round(g.length*unit_m,6)} for p,g in parts.items()}
        names=sorted(parts);geometries=[parts[n] for n in names];tree=shapely.STRtree(geometries)
        contacts=[]
        for i,(a,g) in enumerate(zip(names,geometries)):
            for j in sorted(tree.query(g)):
                if j<=i:continue
                b=names[j]
                for contact in endpoint_connections(g,geometries[j]):
                    x,y=(round(d*unit_m,6) for d in contact)
                    self.cuts[a].add(x);self.cuts[b].add(y);contacts.append(((a,x),(b,y)))
        for a,b in contacts:self.link(self.adj,a,b,0)
        for p,cuts in self.cuts.items():
            rows=sorted(cuts)
            for x,y in zip(rows,rows[1:]):self.link(self.adj,(p,x),(p,y),y-x)

    @staticmethod
    def link(adj,a,b,d):adj[a].append((b,d));adj[b].append((a,d))

    def headings(self,a,b):
        geometry=self.parts[a[0]];start=a[1]/self.unit_m;end=b[1]/self.unit_m
        delta=min(abs(end-start)/2,0.1/self.unit_m)*(1 if end>start else -1)
        def unit(x,y):
            p=geometry.interpolate(x);q=geometry.interpolate(y);dx=q.x-p.x;dy=q.y-p.y
            length=math.hypot(dx,dy)
            return (round(dx/length,12),round(dy/length,12))
        return unit(start,start+delta),unit(end-delta,end)

    def route(self,a,x,b,y,*,max_distance_m=math.inf,initial_heading=None,final_heading=None,direction_rules=None):
        if math.isnan(max_distance_m) or max_distance_m<0:raise ValueError('Invalid distance bound')
        for heading in (initial_heading,final_heading):
            if heading is not None and (len(heading)!=2 or not all(math.isfinite(v) for v in heading) or math.hypot(*heading)==0):
                raise ValueError('Invalid movement heading')
        extra=defaultdict(list);start=(a,round(x,6));end=(b,round(y,6))
        for p,d in (start,end):
            if p not in self.parts or not math.isfinite(d) or not 0<=d<=max(self.cuts[p]):raise ValueError('Invalid track position')
            cuts=sorted(self.cuts[p]);lower=max(z for z in cuts if z<=d);upper=min(z for z in cuts if z>=d)
            for z in {lower,upper}:
                if z!=d:self.link(extra,(p,d),(p,z),abs(z-d))
        if a==b:self.link(extra,start,end,abs(x-y))
        initial=(start,tuple(initial_heading) if initial_heading is not None else None);distance={initial:0};previous={};pending=[(0,0,initial)];settled=set();serial=0;final=None
        while pending:
            d,_,state=heapq.heappop(pending);node,heading=state
            if state in settled:continue
            settled.add(state)
            if node==end and (final_heading is None or heading is not None and sum(a*b for a,b in zip(heading,final_heading))>0):
                final=state;break
            for other,cost in [*self.adj[node],*extra[node]]:
                if d+cost>max_distance_m:continue
                next_heading=heading
                # Contact offsets are rounded to micrometres. Those slivers
                # cannot supply a reliable direction in large survey coordinates.
                if cost>1e-5:
                    if direction_rules and node[0] in direction_rules:
                        sign=1 if other[1]>node[1] else -1
                        if sign not in direction_rules[node[0]]:continue
                    departure,arrival=self.headings(node,other)
                    if heading and sum(a*b for a,b in zip(heading,departure))<=0:continue
                    next_heading=arrival
                next_state=(other,next_heading)
                if d+cost<distance.get(next_state,math.inf):
                    distance[next_state]=d+cost;previous[next_state]=state;serial+=1
                    heapq.heappush(pending,(d+cost,serial,next_state))
        if final is None:return None
        states=[final]
        while states[-1]!=initial:states.append(previous[states[-1]])
        nodes=[s[0] for s in reversed(states)];segments=[];contacts=[]
        for p,q in zip(nodes,nodes[1:]):
            if p[0]!=q[0]:contacts.append(dict(from_part=p[0],from_m=p[1],to_part=q[0],to_m=q[1]));continue
            if p[1]==q[1]:continue
            if segments and segments[-1]['part_id']==p[0] and segments[-1]['to_m']==p[1]:
                segments[-1]['to_m']=q[1];segments[-1]['length_m']=abs(segments[-1]['from_m']-q[1])
            else:segments.append(dict(part_id=p[0],from_m=p[1],to_m=q[1],length_m=abs(q[1]-p[1])))
        return dict(segments=segments,contacts=contacts,length_m=distance[final],approved_for_simulation=False,
            limitation='Geometry evidence only; review track directions, reversal room and operating permission')


def build(paths_file,output):
    root=Path(__file__).resolve().parents[1]
    from expanded_operating import load_profiles
    speed=next(r['value'] for r in load_profiles()['operating'] if r['name']=='mainline_speed_cap')
    templates={r['trip_id']:r['pattern_id'] for r in pq.read_table(root/'data/trip_templates.parquet').to_pylist()}
    stops=defaultdict(list);timings=defaultdict(list)
    for r in pq.read_table(root/'data/stop_times.parquet').to_pylist():stops[r['trip_id']].append(r)
    for trip,rows in stops.items():
        rows.sort(key=lambda r:r['stop_sequence'])
        for a,b in zip(rows,rows[1:]):
            seconds=b['arrival_s']-a['departure_s']
            if seconds<0:raise ValueError('Negative scheduled interval')
            timings[templates[trip],a['stop_id'],b['stop_id']].append(seconds)
    graph=ContactGraph({r['part_id']:shapely.from_wkb(r['wkb_native']) for r in pq.read_table(root/'data/all_track_parts.parquet').to_pylist()})
    paths=pq.read_table(paths_file).to_pylist();pairs={}
    # Candidate endpoints are the contacts of the two parts. Connecting actual
    # station positions is required; never report a zero-length contact as the
    # whole interstation journey.
    for path in paths:
        locations=path['platform_locations']
        for a,b in zip(locations,locations[1:]):
            if not a['part_id'] or not b['part_id'] or a['part_id']==b['part_id']:continue
            key=(a['part_id'],a['station_centre_offset_m'],b['part_id'],b['station_centre_offset_m'])
            if key not in pairs:pairs[key]=dict(from_platform=a['platform_id'],to_platform=b['platform_id'],
                services=set(),patterns=set(),timing_by_pattern={})
            pairs[key]['services'].add(path['service']);pairs[key]['patterns'].add(path['pattern_id'])
            values=timings[path['pattern_id'],a['platform_id'],b['platform_id']]
            if not values:raise ValueError('Missing requested timetable interval')
            pairs[key]['timing_by_pattern'][path['pattern_id']]=dict(min_s=min(values),max_s=max(values))
    for key,row in pairs.items():
        # An optimistic bound: even instant acceleration at the approved cap
        # cannot cover more distance. It excludes remote yard loops without
        # introducing a new corridor-width or operating-permission assumption.
        bound=speed*max(r['max_s'] for r in row['timing_by_pattern'].values())
        row['max_distance_m']=bound;row['path']=graph.route(*key,max_distance_m=bound)
        row['optimistic_motion_s']=row['path']['length_m']/speed if row['path'] else None
        row['status']='candidate_requires_operating_review' if row['path'] else 'no_path_within_timetable_distance_bound'
    rows=[dict(r,services=sorted(r['services']),patterns=sorted(r['patterns'])) for _,r in sorted(pairs.items())]
    output.mkdir(parents=True,exist_ok=False)
    (output/'candidates.json').write_text(json.dumps(rows,indent=2))
    report=dict(required_pairs=len(rows),continuous_geometry=sum(r['path'] is not None for r in rows),
        no_path_within_bound=[dict(from_platform=r['from_platform'],to_platform=r['to_platform'],services=r['services'],
            max_distance_m=r['max_distance_m']) for r in rows if r['path'] is None],
        speed_cap_m_s=speed,approved_movements=0,simulation_ready=False,
        source_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (paths_file,
            root/'data/all_track_parts.parquet',root/'data/trip_templates.parquet',root/'data/stop_times.parquet',
            root/'configs/expanded_operating_assumptions.json',Path(__file__),Path(__file__).with_name('expanded_paths.py'))})
    (output/'coverage.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--paths',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True)
    a=p.parse_args();build(a.paths,a.output_dir)
