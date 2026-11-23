"""Observe why the faster 8 Av path cannot be used when the slow one starts."""
import json
from run_physical_baseline import LBaseline,ROOT

sim=LBaseline();e=sim.engine;original=e.coordinator.permits;observations=[]
def permits(v,task,routes):
    allowed=original(v,task,routes)
    if not allowed or e.now<sim.start or len(task.alternatives)!=2 or not task.label.startswith('service:'):return allowed
    iid=task.label[len('service:'):].rsplit(':',1)[0]
    if sim.records[iid]['destination']!='L01' or routes is not e.pending_routes[v][0]:return allowed
    if not e.p.can_acquire(v,set().union(*(r.resources for r in routes))):return allowed
    needed=set().union(*(r.resources for r in e.pending_routes[v][1]))
    blocked={r:e.p.owner[r] for r in needed if e.p.owner.get(r,v)!=v}
    blockers=[]
    for owner in sorted(set(blocked.values())):
        resources=[r for r,b in blocked.items() if b==owner]
        releases={r:min((event[0] for event in e.events if event[2]==owner and event[4]=='release' and event[5]==r),default=None) for r in resources}
        blockers.append(dict(vehicle=owner,position=e.position_at(owner,e.now),
            pending=e.pending[owner][0].label if owner in e.pending else None,
            ready=e.pending[owner][0].earliest if owner in e.pending else None,
            resources=[dict(resource=r,release_after_s=None if releases[r] is None else releases[r]-e.now) for r in resources]))
    observations.append(dict(vehicle=v,instance_id=iid,time=e.now,target=task.target,blockers=blockers))
    return allowed
e.coordinator.permits=permits
for v,r in sorted(sim.initial.items()):e.add(v,sim.program(v),r['part_id'],r['centre_m'])
e.run(sim.start+86400)
(ROOT/'arrival_choice_investigation/slow_path_blockers.json').write_text(json.dumps(observations,indent=2)+'\n')
print(json.dumps(dict(observations=len(observations))))
