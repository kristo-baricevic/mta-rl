"""Fixed three-level prescribed-track tree and eight nearby physical trains.

Tree branching is capped at two in stable segment order; omitted branches are
counted. These are observed prescribed paths, never route-selection actions.
"""
TRACK_FIELDS=('distance','length','limit','occupied','valid')
TRAIN_FIELDS=('distance','speed','route_relation','occupied','valid')
FEATURES=tuple(f'track_{i}_{field}' for i in range(14) for field in TRACK_FIELDS)+tuple(
    f'nearby_{i}_{field}' for i in range(8) for field in TRAIN_FIELDS)
SCALES=(2000,2000,20,1,1)*14+(2000,20,2,1,1)*8


def neighborhood(env,observation):
    e=env.sim.engine;vehicle=observation.vehicle_id
    rolling=e.rolling.states.get(vehicle) if e.rolling else None
    terminal=e.service_motion.states.get(vehicle) if e.service_motion else None
    pending=e.pending.get(vehicle)
    x=0.
    if terminal:
        paths=[terminal['routes'][terminal['phase']:]];x=terminal['x']
    elif rolling:paths=[[rolling['route']]];x=rolling['x']
    elif pending:paths=e.pending_routes[vehicle]
    else:return (0.,)*len(FEATURES),dict(track_branches=0,nearby_trains=0)
    sequences=[[s for r in path for s in r.segments] for path in paths]
    roots={};relevant={};ownpart,ownpos=e.positions[vehicle]
    for segments in sequences:
        node=roots;distance=-x
        for s in segments:
            if distance+s['length_m']<=0:distance+=s['length_m'];continue
            key=(s['part_id'],s['from_m'],s['to_m'],s['speed_cap_m_s'])
            relevant.setdefault(s['part_id'],[]).append((distance,s))
            node=node.setdefault(key,dict(segment=s,distance=max(0.,distance),children={}))['children']
            distance+=s['length_m']
    values=[];parents=[roots];omitted=0
    for depth in range(3):
        children=[]
        for parent in parents:
            keys=sorted(parent);omitted+=max(0,len(keys)-2)
            for index in range(2):
                if index>=len(keys):values.extend((0.,)*5);children.append({});continue
                node=parent[keys[index]];s=node['segment'];part=s['part_id']
                occupied=any(v!=vehicle and p==part and min(s['from_m'],s['to_m'])<=pos<=max(s['from_m'],s['to_m']) for v,(p,pos) in e.positions.items())
                values.extend((node['distance'],s['length_m'],s['speed_cap_m_s'],float(occupied),1.));children.append(node['children'])
        parents=children
    neighbors=[]
    for v,(part,pos) in e.positions.items():
        if v==vehicle:continue
        distances=[]
        if part==ownpart:distances.append(abs(pos-ownpos))
        for offset,s in relevant.get(part,()):
            if min(s['from_m'],s['to_m'])<=pos<=max(s['from_m'],s['to_m']):distances.append(abs(offset+abs(pos-s['from_m'])))
        if not distances:continue
        r=e.rolling.states.get(v) if e.rolling else None
        t=e.service_motion.states.get(v) if e.service_motion else None
        speed=r['speed'] if r else t['speed'] if t else 0.
        neighbors.append((min(distances),v,speed,1. if part==ownpart else 2.))
    neighbors.sort(key=lambda r:(r[0],r[1]))
    for distance,v,speed,relation in neighbors[:8]:values.extend((distance,speed,relation,1.,1.))
    values.extend((0.,)*5*(8-min(8,len(neighbors))))
    return tuple(values),dict(track_branches=omitted,nearby_trains=max(0,len(neighbors)-8))
