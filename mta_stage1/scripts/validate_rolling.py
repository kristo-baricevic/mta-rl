"""Independent continuous separation check for two-train stopping fixtures."""
import bisect,json
from pathlib import Path
from physical_core import Engine,Protection,Task

def segment(a,b):
    return dict(part_id='track',from_m=a,to_m=b,length_m=abs(b-a),speed_cap_m_s=20.)

def derivatives(engine,vehicle,time):
    trajectories=[r for r in engine.trajectories if r[0]==vehicle and r[1]<=time<r[2]]
    if not trajectories:return 0.,0.
    _,start,end,route,motion=trajectories[-1]
    t=time-start
    piece=next(p for p in motion.pieces if p[0]<=t<p[1])
    a,b,x,v,acc=piece
    return v+acc*(t-a),acc

def minimum_gap(engine,lead,follow,end):
    # On each interval the difference between positions is quadratic.
    # Its minimum occurs at an endpoint or a zero of relative velocity.
    times={0.,end}
    for vehicle,a,b,route,motion in engine.trajectories:
        if vehicle in [lead,follow]:
            times|={a+t for p in motion.pieces for t in p[:2] if a+t<=end}
    times=sorted(times);candidates=set(times)
    for a,b in zip(times,times[1:]):
        m=(a+b)/2;va,aa=derivatives(engine,lead,m);vb,ab=derivatives(engine,follow,m)
        if abs(aa-ab)>1e-12:
            root=m-(va-vb)/(aa-ab)
            if a<root<b:candidates.add(root)
    return min(engine.position_at(lead,t)[1]-engine.position_at(follow,t)[1] for t in candidates)

def run(step,stop_time,instant):
    e=Engine(Protection({'track':5000},{},length=150,margin=25),0,
             rolling_parts={'track'},step_s=step)
    def program(a):yield Task('mainline',[[dict(segments=[segment(a,3500)])]],0)
    e.add('A',program(1000),'track',1000);e.add('B',program(750),'track',750)
    e.event(stop_time,0,'emergency_stop','A',dict(instant=instant));e.run(180)
    gap=minimum_gap(e,'A','B',180)
    follower_accels=[p[4] for v,a,b,r,m in e.trajectories if v=='B' for p in m.pieces]
    assert gap>=175-1e-5,gap
    assert min(follower_accels)>=-1.1-1e-9
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage(.25)['unprotected_body_samples']
    assert e.rolling.states['B']['speed']<1e-6
    return dict(step_s=step,stop_time_s=stop_time,instant=instant,
                minimum_centre_spacing_m=gap,minimum_body_gap_m=gap-150,
                follower_stopped=True,minimum_follower_acceleration=min(follower_accels),
                envelope=e.rolling.report())

if __name__=='__main__':
    rows=[run(step,t,instant) for step in [1,.5,.25] for t in [35.3,130.3] for instant in [False,True]]
    out=Path(__file__).resolve().parents[1]/'rolling_investigation'
    out.mkdir(exist_ok=True)
    (out/'emergency_stop_validation.json').write_text(json.dumps(rows,indent=2)+'\n')
    print(json.dumps(dict(cases=len(rows),minimum_body_gap_m=min(r['minimum_body_gap_m'] for r in rows),
                         all_followers_stopped=True),indent=2))
