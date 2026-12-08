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


class DeadlockWatchdog:
    """Fail-fast detector covering all 4 stall modes:
    1. Coordinator admission wait (coordinator.last_denial)
    2. Direction-protection wait (direction_protection.last_denial)
    3. Stopped mid-track in motion (rolling speed == 0 at unchanged position)
    4. Dispatch wait (pending with earliest <= now)
    """

    def __init__(self, abort_s=120.0, check_interval_s=30.0):
        self.abort_s = float(abort_s)
        self.check_interval_s = float(check_interval_s)
        self._next_check = None
        self._adm_since = {}       # vehicle -> (key, first_s) while blocker not progressing
        self._dir_since = {}       # vehicle -> (key, first_s)
        self._stopped_since = {}   # vehicle -> (key, first_s)
        self._dispatch_since = {}  # vehicle -> (key, first_s)

    @staticmethod
    def _blocker_progressing(engine, vid):
        """Follow blocker chain; True if root blocker is moving or waiting for a future scheduled departure (no cycle)."""
        if not vid:
            return False
        rolling_states = engine.rolling.states if getattr(engine, 'rolling', None) else {}
        coord = getattr(engine, 'coordinator', None)
        dp = getattr(coord, 'direction_protection', None) if coord is not None else None
        cur = vid
        seen = set()
        for _ in range(40):
            if not cur or cur in seen:
                return False  # cycle or dead end
            seen.add(cur)
            st = rolling_states.get(cur)
            if st is not None and st['speed'] > 1e-6:
                return True
            if cur in engine.pending:
                task, _ = engine.pending[cur]
                if task.earliest > engine.now + 1e-7:
                    return True
            # Follow next blocker in chain
            nxt = None
            if coord is not None:
                row = getattr(coord, 'last_denial', {}).get(cur)
                if row and (engine.now - row['last_s']) <= 60.0 and row.get('other'):
                    nxt = row['other']
            if nxt is None and dp is not None:
                dpd = getattr(dp, 'last_denial', {}).get(cur)
                if dpd and dpd[1]:
                    nxt = dpd[1]
            if nxt is None and cur in engine.positions:
                info = vehicle_state(engine, cur)
                owners = [b.get('owner') for b in info.get('blockers', []) if b.get('owner')]
                if owners:
                    nxt = owners[0]
            cur = nxt
        return False

    def check(self, engine):
        """Return a stall dict if any vehicle has been stalled >= abort_s on a non-progressing blocker, else None."""
        if self.abort_s <= 0:
            return None
        now = engine.now
        if self._next_check is not None and now < self._next_check:
            return None
        self._next_check = now + self.check_interval_s
        coord = getattr(engine, 'coordinator', None)
        dp = getattr(coord, 'direction_protection', None) if coord is not None else None
        ctrl_stops = getattr(engine, 'controlled_stops', None)
        rolling_states = engine.rolling.states if getattr(engine, 'rolling', None) else {}

        # 1. Coordinator admission denial (only count time while blocker is NOT progressing)
        if coord is not None:
            active_adm = {}
            for vid, row in list(getattr(coord, 'last_denial', {}).items()):
                if (now - row['last_s']) > max(60.0, self.check_interval_s * 2):
                    continue
                if self._blocker_progressing(engine, row.get('other')):
                    continue
                key = (row['label'], row['reason'], row['other'])
                prev = self._adm_since.get(vid)
                first_s = prev[1] if prev and prev[0] == key else now
                active_adm[vid] = (key, first_s)
                if (now - first_s) >= self.abort_s:
                    return dict(
                        kind='admission_wait',
                        vehicle_id=vid,
                        duration_s=now - first_s,
                        label=row['label'],
                        reason=row['reason'],
                        other=row['other'],
                    )
            self._adm_since = active_adm

        # 2. Direction-protection denial (only while blocker is NOT progressing)
        if dp is not None:
            active_dp = {}
            for vid, (reason, other) in list(getattr(dp, 'last_denial', {}).items()):
                st = rolling_states.get(vid)
                if st is None or st['speed'] > 1e-6:
                    continue
                if self._blocker_progressing(engine, other):
                    continue
                key = (st['task'].label, reason, other)
                prev = self._dir_since.get(vid)
                first_s = prev[1] if prev and prev[0] == key else now
                active_dp[vid] = (key, first_s)
                if (now - first_s) >= self.abort_s:
                    return dict(
                        kind='direction_protection_wait',
                        vehicle_id=vid,
                        duration_s=now - first_s,
                        label=st['task'].label,
                        reason=reason,
                        other=other,
                    )
            self._dir_since = active_dp

        # 3. Stopped mid-track in rolling motion
        active_stopped = {}
        for vid, st in rolling_states.items():
            if not st.get('expanded') or st['speed'] > 1e-6 or st.get('halted'):
                continue
            if ctrl_stops is not None and ctrl_stops.blocked(vid):
                continue
            info = vehicle_state(engine, vid)
            owners = sorted({b.get('owner') for b in info.get('blockers', []) if b.get('owner')})
            if owners and all(self._blocker_progressing(engine, o) for o in owners):
                continue
            key = (st['task'].label, round(st['x'], 2))
            prev = self._stopped_since.get(vid)
            first_s = prev[1] if prev and prev[0] == key else now
            active_stopped[vid] = (key, first_s)
            if (now - first_s) >= self.abort_s:
                return dict(
                    kind='stopped_in_motion',
                    vehicle_id=vid,
                    duration_s=now - first_s,
                    label=st['task'].label,
                    reason='physical_occupancy',
                    other=owners[0] if owners else None,
                    blockers=owners,
                )
        self._stopped_since = active_stopped

        # 4. Pending dispatch wait (eligible to move, earliest <= now, blocker not progressing)
        active_dispatch = {}
        expanded_vs = getattr(coord, 'vehicles', None)
        for vid, (task, age) in engine.pending.items():
            if expanded_vs is not None and vid not in expanded_vs:
                continue
            if task.earliest > now + 1e-7:
                continue
            if ctrl_stops is not None and ctrl_stops.blocked(vid):
                continue
            info = vehicle_state(engine, vid)
            owners = sorted({b.get('owner') for b in info.get('blockers', []) if b.get('owner')})
            if owners and all(self._blocker_progressing(engine, o) for o in owners):
                continue
            key = (task.label, tuple(owners))
            prev = self._dispatch_since.get(vid)
            first_s = prev[1] if prev and prev[0] == key else now
            active_dispatch[vid] = (key, first_s)
            if (now - first_s) >= self.abort_s:
                return dict(
                    kind='dispatch_wait',
                    vehicle_id=vid,
                    duration_s=now - first_s,
                    label=task.label,
                    reason='dispatch_blocked',
                    other=owners[0] if owners else None,
                    blockers=owners,
                )
        self._dispatch_since = active_dispatch
        return None
