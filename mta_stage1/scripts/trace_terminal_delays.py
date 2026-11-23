"""Record the actual owners blocking each movement after 30 seconds of waiting.

This observes the simulator without changing dispatch or the timetable. Each
request gets one snapshot; durations are measured separately in protection_waits.
"""
import json
from run_physical_baseline import LBaseline, ROOT

def run():
    sim=LBaseline();e=sim.engine;original=e.dispatch;seen=set();snapshots=[]
    def dispatch():
        original()
        for v,(task,age) in e.pending.items():
            key=(v,task.label,age)
            if e.now<sim.start or e.now-age<30 or key in seen:continue
            seen.add(key);alternatives=[]
            for routes in e.pending_routes[v]:
                blockers={}
                for route in routes:
                    for resource in route.resources:
                        owner=e.p.owner.get(resource)
                        if owner is not None and owner!=v:
                            blockers.setdefault(owner,set()).add(resource[:2])
                alternatives.append([dict(vehicle=b,resources=sorted(rs),
                    position=e.position_at(b,e.now),
                    pending=e.pending[b][0].label if b in e.pending else None,
                    ready=e.pending[b][0].earliest if b in e.pending else None)
                    for b,rs in sorted(blockers.items())])
            snapshots.append(dict(vehicle=v,label=task.label,time=e.now,
                                  requested=age,alternatives=alternatives))
    e.dispatch=dispatch
    summary=sim.run()
    out=ROOT/'terminal_investigation';out.mkdir(exist_ok=True)
    (out/'blocking_snapshots.json').write_text(json.dumps(snapshots,indent=2))
    print(json.dumps(dict(summary=summary,snapshots=len(snapshots)),indent=2))

if __name__=='__main__':run()
