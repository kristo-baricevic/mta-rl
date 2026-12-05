"""Read-only wait traces for the expanded physical baseline."""
from expanded_rolling import window,junction_windows


def vehicle_state(engine,vehicle):
    row=dict(vehicle_id=vehicle,position=engine.positions[vehicle],blockers=[])
    state=engine.rolling.states.get(vehicle)
    if state is not None and state.get('expanded'):
        route=state['route'];x=state['x'];speed=state['speed'];accel,brake=engine.kinematics(vehicle)
        reach=min(route.distance,x+speed+.5*accel+(speed+accel)**2/(2*brake))
        candidates=window(route,x,reach)
        for enter,leave in junction_windows(route,x,reach):
            candidates+=window(route,enter,leave)
        blocked={r:(a,b,engine.p.owner[r]) for a,b,r in candidates if engine.p.owner.get(r,vehicle)!=vehicle}
        row.update(kind='moving' if speed>1e-6 else 'stopped',label=state['task'].label,
            requested_s=state['age'],speed_m_s=speed,distance_m=x,remaining_m=route.distance-x,
            route_start=route.start,route_end=route.end,
            blockers=[dict(resource=r,enter=a,leave=b,owner=owner) for r,(a,b,owner) in sorted(blocked.items())])
    elif vehicle in engine.pending:
        task,age=engine.pending[vehicle]
        row.update(kind='scheduled_wait' if task.earliest>engine.now+1e-7 else 'dispatch_wait',
                   label=task.label,requested_s=age,earliest_s=task.earliest)
        if row['kind']=='dispatch_wait':
            resources=set().union(*(r.resources for paths in engine.pending_routes[vehicle] for r in paths))
            row['blockers']=[dict(resource=r,owner=engine.p.owner[r]) for r in sorted(resources)
                             if engine.p.owner.get(r,vehicle)!=vehicle]
    else:row['kind']='legacy_motion_or_finished'
    denial=getattr(engine.coordinator,'last_denial',{}).get(vehicle)
    if denial and denial['label']==row.get('label') and denial['last_s']>=engine.now-2:
        row['admission_wait']=denial
        row['blockers']=[dict(owner=denial['other'],reason=denial['reason'])]
    return row


def snapshot(sim):
    engine=sim.engine
    states={v:vehicle_state(engine,v) for v in sorted(engine.positions)}
    overdue=[dict(trip_id=tid,vehicle_id=r['vehicle_id'],overdue_s=engine.now-r['requested_arrival_s'])
        for tid,r in sim.records.items() if r['requested_arrival_s']<=engine.now and r['arrival_s'] is None]
    return dict(clock_s=engine.now,overdue=overdue,vehicles=states)


class WaitTrace:
    def __init__(self):self.next_sample=0.;self.rows=[];self.active={}

    def sample(self,sim):
        e=sim.engine
        if e.now<self.next_sample:return
        self.next_sample=e.now+60
        current={}
        for v in sorted(sim.initial):
            state=vehicle_state(e,v)
            if state['kind'] not in ('stopped','dispatch_wait') or not state['blockers']:continue
            key=(state['label'],tuple(sorted({r['owner'] for r in state['blockers']})))
            previous=self.active.get(v)
            if previous and previous[0]==key:previous[1]['last_observed_s']=e.now;current[v]=previous
            else:
                row=dict(first_observed_s=e.now,last_observed_s=e.now,**state)
                self.rows.append(row);current[v]=(key,row)
        self.active=current
