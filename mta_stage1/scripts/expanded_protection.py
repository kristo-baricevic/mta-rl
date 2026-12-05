"""Build shared protection resources from exact source track contacts."""
from collections import defaultdict
import math
from expanded_connectors import ContactGraph
from physical_core import Protection


def contact_groups(graph,switch_parts=()):
    parent={};switch_parts=set(switch_parts)
    def root(x):
        parent.setdefault(x,x)
        if parent[x]!=x:parent[x]=root(parent[x])
        return parent[x]
    for node,edges in graph.adj.items():
        for other,cost in edges:
            if cost==0:
                a,b=root(node),root(other)
                if a!=b:parent[max(a,b)]=min(a,b)
    clusters=defaultdict(list)
    for node in parent:clusters[root(node)].append(node)
    groups={}
    for index,(_,nodes) in enumerate(sorted(clusters.items())):
        intervals={}
        for part,x in nodes:
            a=max(0.,x-.01);b=min(max(graph.cuts[part]),x+.01)
            if part in intervals:a=min(a,intervals[part][0]);b=max(b,intervals[part][1])
            intervals[part]=[a,b]
        group=dict(parts=[],mainline_intervals_m=intervals)
        connectors=set(intervals)&switch_parts
        lanes=set(intervals)-connectors
        # Separately identified running tracks can be drawn on the same
        # centreline in the source. Do not turn that cartographic overlap into
        # a shared track. Only split collinear contacts with a known connector;
        # genuine crossing angles, unknown contacts and aliases stay exclusive.
        headings=[]
        for part in sorted(lanes):
            x=sum(intervals[part])/2;geometry=graph.parts[part]
            a=geometry.interpolate(max(0.,x-.1)/graph.unit_m)
            b=geometry.interpolate(min(max(graph.cuts[part]),x+.1)/graph.unit_m)
            length=math.hypot(b.x-a.x,b.y-a.y)
            headings.append(((b.x-a.x)/length,(b.y-a.y)/length) if length else (0.,0.))
        if connectors and len(lanes)>1 and all(abs(sum(a*b for a,b in zip(headings[0],h)))>=1-1e-8 for h in headings):
            group=dict(parts=sorted(connectors),mainline_intervals_m={p:intervals[p] for p in lanes},
                separate_parallel_tracks=True,connector_lanes={p:sorted(lanes) for p in connectors})
        groups[f'contact:{index:04d}']=group
    # Exact duplicate source geometries are one physical track, not additional
    # capacity. These short aliases conservatively share their entire resource.
    by_shape=defaultdict(list)
    import shapely
    for part,geometry in graph.parts.items():by_shape[shapely.normalize(shapely.force_2d(geometry)).wkb].append(part)
    for index,parts in enumerate(sorted(v for v in by_shape.values() if len(v)>1)):
        groups[f'alias:{index:04d}']=dict(parts=parts,mainline_intervals_m={})
    return groups


def parking_boundaries(lengths,positions,margin,cell=25,junctions=None):
    cuts=defaultdict(set)
    for part,values in (junctions or {}).items():
        if any(1e-5<x<lengths[part]-1e-5 for x in values):cuts[part].update(values)
    for p in positions:
        part=p['part_id'];half=p['max_train_length_m']/2+margin/2
        cuts[part].update((max(0.,p['centre_m']-half),min(lengths[part],p['centre_m']+half)))
    for part,values in cuts.items():
        values.update(min(lengths[part],i*cell) for i in range(math.ceil(lengths[part]/cell)+1))
    return {p:sorted(v) for p,v in cuts.items()}


def make_protection(graph,positions,vehicle_lengths,margin=25):
    lengths={p:max(cuts) for p,cuts in graph.cuts.items()}
    return Protection(lengths,contact_groups(graph),margin=margin,vehicle_lengths=vehicle_lengths,
                      cell_boundaries=parking_boundaries(lengths,positions,margin,junctions=graph.cuts),path_local_margin=True)
