"""Protect opposing empty moves throughout a journey, including middle sections.

These are direction reservations, not whole-route occupancy locks. Normal
following remains governed by the existing braking and spacing protection.
"""
from expanded_rolling import window,junction_windows,junction_window_resources
from types import SimpleNamespace


class DirectionProtection:
    def __init__(self,engine,directions):
        self.e=engine;self.directions=directions;self.claims=[];self.last_denial={}
        self._tick_active=False;self._tick_dir_res={};self._tick_dir_active=[]

    def _tick_add_claim(self,claim):
        cres,cpieces=self.active_claim(claim)
        idx=len(self._tick_dir_active)
        self._tick_dir_active.append((claim,cres,cpieces))
        dres=self._tick_dir_res
        for r in cres:
            bucket=dres.get(r)
            if bucket is None:dres[r]=[idx]
            else:bucket.append(idx)

    def _begin_tick(self):
        self._tick_active=True
        self._tick_dir_res={}
        self._tick_dir_active=[]
        for claim in self.claims:
            self._tick_add_claim(claim)

    def _end_tick(self):
        self._tick_active=False
        self._tick_dir_res={}
        self._tick_dir_active=[]

    def sections(self,route,task):
        from expanded_coordination import slice_segments,directed_pieces
        if not task.label.startswith('expanded_empty:'):return []
        if hasattr(route,'opposing_sections'):return route.opposing_sections
        boundary,_,prefix=self.e.coordinator.scope(route,task)
        # The existing coordinator already protects the yard exit and final
        # approach. Add direction protection only where a long journey has an
        # intervening stretch; competing terminal reservations can deadlock.
        if boundary<=prefix.distance+1e-7:
            route.opposing_sections=[];return []
        spans=[];cursor=0.;pad=route.length/2+self.e.p.margin/2
        rev_spans_by_part=getattr(self.e.coordinator,'reversal_spans',{})
        for seg in route.segments:
            direction=1 if seg['to_m']>seg['from_m'] else -1
            allowed=self.directions.get(seg['part_id'])
            seg_lo,seg_hi=sorted((seg['from_m'],seg['to_m']))
            if allowed and (direction not in allowed or len(allowed)>1):
                entries=[a for r,(a,b) in route.spans.items() if r[0]=='cell' and r[1]==seg['part_id']
                         and b>=cursor-pad and a<=cursor+seg['length_m']+pad]
                start=max(0.,min([cursor-pad,*entries])-1e-5);end=min(route.distance,cursor+seg['length_m']+pad)
                # Stop before the complete junction, not inside its crossing.
                for a,b in junction_windows(route,start,end):
                    start=max(0.,min(start,a-1e-5));end=min(route.distance,max(end,b+1e-5))
                is_twoway=bool(allowed) and len(allowed)>1
                if spans and start<=spans[-1][1]:spans[-1]=(spans[-1][0],max(end,spans[-1][1]),spans[-1][2]|{seg['part_id']},spans[-1][3] or is_twoway)
                else:spans.append((start,end,{seg['part_id']},is_twoway))
            else:
                for ra,rb in rev_spans_by_part.get(seg['part_id'],()):
                    ov_lo=max(seg_lo,ra);ov_hi=min(seg_hi,rb)
                    if ov_hi-ov_lo<=1e-6:continue
                    d_lo=cursor+(ov_lo-seg['from_m'] if direction>0 else seg['from_m']-ov_hi)
                    d_hi=cursor+(ov_hi-seg['from_m'] if direction>0 else seg['from_m']-ov_lo)
                    start=max(0.,d_lo-pad-1e-5);end=min(route.distance,d_hi+pad)
                    for a,b in junction_windows(route,start,end):
                        start=max(0.,min(start,a-1e-5));end=min(route.distance,max(end,b+1e-5))
                    if spans and start<=spans[-1][1]:spans[-1]=(spans[-1][0],max(end,spans[-1][1]),spans[-1][2]|{seg['part_id']},True)
                    else:spans.append((start,end,{seg['part_id']},True))
            cursor+=seg['length_m']
        result=[]
        for start,end,parts,twoway in spans:
            if end<=prefix.distance+1e-7 or start>=boundary-1e-7:continue
            local=SimpleNamespace(segments=slice_segments(route.segments,start,end),length=route.length)
            all_res={r for _,_,r in window(route,start,end)}
            hold_res={r for r in all_res if r[0]!='cell' or r[1] in parts}
            result.append(dict(start=start,end=end,resources=all_res,hold_resources=hold_res or all_res,pieces=directed_pieces([local]),twoway=twoway))
        route.opposing_sections=result
        return result

    def cleanup(self):
        kept=[]
        for claim in self.claims:
            occupied=bool(self.e.p.held.get(claim['vehicle'],set()) & claim['section']['hold_resources'])
            claim['entered']|=occupied
            state=self.e.rolling.states.get(claim['vehicle'])
            pending=self.e.pending.get(claim['vehicle'],(None,))[0]
            same=(state and state['task'] is claim['task']) or pending is claim['task']
            if occupied or (not claim['entered'] and same):kept.append(claim)
        self.claims=kept

    def active_claim(self,claim):
        from expanded_coordination import directed_pieces,slice_segments
        sec=claim['section'];v=claim['vehicle']
        state=self.e.rolling.states.get(v)
        if state and state['task'] is claim['task'] and state['x']>sec['start']+1e-7:
            route=state['route'];x=state['x']
            held=self.e.p.held.get(v,set())
            if x<sec['end']-1e-7:
                res=({r for _,_,r in window(route,x,sec['end'])}|held)&sec['resources']
                pieces=directed_pieces([SimpleNamespace(segments=slice_segments(route.segments,x,sec['end']),length=route.length)])
            else:
                res=held&sec['resources']
                pieces=directed_pieces([SimpleNamespace(segments=slice_segments(route.segments,max(0.,x-1e-3),min(route.distance,x+1e-3)),length=route.length)])
            return res,pieces
        if claim['entered'] and not (state and state['task'] is claim['task']):
            return self.e.p.held.get(v,set())&sec['resources'],sec['pieces']
        return sec['resources'],sec['pieces']

    def conflicting_claim(self,vehicle,routes,check_target=False):
        from expanded_coordination import directed_pieces,opposing
        self.cleanup();resources=set().union(*(r.resources for r in routes));pieces=directed_pieces(routes)
        target=self.e.p.parked(*routes[-1].end,vehicle=vehicle) if (check_target and routes) else None
        for claim in self.claims:
            if claim['vehicle']!=vehicle:
                cres,cpieces=self.active_claim(claim)
                if resources & cres and opposing(pieces,cpieces) and not self.e.coordinator._physically_blocks(vehicle,claim['vehicle']):
                    return claim['vehicle']
                if target and claim['section'].get('twoway') and (target & cres):
                    st=self.e.rolling.states.get(claim['vehicle'])
                    if st is None or not self.e.coordinator.ahead_of_claim(vehicle,routes,claim['vehicle'],[st['route']]):
                        return claim['vehicle']
        return None

    def limit(self,vehicle,task,route,x,reach):
        from expanded_coordination import directed_pieces,opposing,slice_segments
        tick=self._tick_active
        if not tick:self.cleanup()
        self.last_denial.pop(vehicle,None);e=self.e;p=e.p;limit=route.distance
        scan_reach=min(route.distance,reach+1e-3)
        nearby=window(route,x,scan_reach);pieces=None
        junc_res=junction_window_resources(route,x,scan_reach)
        junc_entries=[(ja,r) for ja,jb,jrs in junc_res if ja>=x-1e-7 for r in jrs] if junc_res else ()
        # Every train must respect a counterflow move that has already entered
        # or been authorized to enter. Test the remaining path only.
        st_v=e.rolling.states.get(vehicle) if getattr(e,'rolling',None) else None
        v_speed=st_v['speed'] if st_v else 0.
        _,v_brake=e.kinematics(vehicle)
        v_stop=x+(v_speed*v_speed/(2*v_brake) if v_brake>0 else 0.)
        dropped_unentered=[]
        if tick:
            dres=self._tick_dir_res
            if dres:
                hit_idxs=set()
                for _,_,r in nearby:
                    b=dres.get(r)
                    if b is not None:hit_idxs.update(b)
                for _,r in junc_entries:
                    b=dres.get(r)
                    if b is not None:hit_idxs.update(b)
                for idx in sorted(hit_idxs):
                    claim,cres,cpieces=self._tick_dir_active[idx]
                    if claim['vehicle']==vehicle or not cres:continue
                    overlaps=[a for a,_,r in nearby if r in cres and a>=x-1e-7]
                    if junc_entries:overlaps.extend(ja for ja,r in junc_entries if r in cres)
                    if not overlaps:continue
                    if pieces is None:pieces=directed_pieces([SimpleNamespace(segments=slice_segments(route.segments,x,route.distance),length=route.length)])
                    if opposing(pieces,cpieces) and not e.coordinator._physically_blocks(vehicle,claim['vehicle']):
                        boundary=min(overlaps)-1e-5
                        if not claim['entered'] and v_speed>1e-6 and boundary<v_stop-1e-4:
                            dropped_unentered.append(claim)
                            continue
                        if boundary<limit:
                            limit=boundary;self.last_denial[vehicle]=('opposing_direction_reserved',claim['vehicle'])
        else:
            for claim in self.claims:
                if claim['vehicle']==vehicle:continue
                cres,cpieces=self.active_claim(claim)
                if not cres:continue
                overlaps=[a for a,_,r in nearby if r in cres and a>=x-1e-7]
                if junc_entries:overlaps.extend(ja for ja,r in junc_entries if r in cres)
                if not overlaps:continue
                if pieces is None:pieces=directed_pieces([SimpleNamespace(segments=slice_segments(route.segments,x,route.distance),length=route.length)])
                if opposing(pieces,cpieces) and not e.coordinator._physically_blocks(vehicle,claim['vehicle']):
                    boundary=min(overlaps)-1e-5
                    if not claim['entered'] and v_speed>1e-6 and boundary<v_stop-1e-4:
                        dropped_unentered.append(claim)
                        continue
                    if boundary<limit:
                        limit=boundary;self.last_denial[vehicle]=('opposing_direction_reserved',claim['vehicle'])
        if dropped_unentered:
            drop_ids={id(c) for c in dropped_unentered}
            self.claims=[c for c in self.claims if id(c) not in drop_ids]
            if tick:self._begin_tick()
        # Also stop clear of an opposing coordinator reservation (such as a
        # train reversing out of a mainline track ahead) during a long leg.
        coord=e.coordinator
        if not tick:coord.cleanup()
        if vehicle not in coord.claims:
            if tick:
                cres_idx=coord._tick_coord_res
                if cres_idx:
                    hit_others=set()
                    for a,_,r in nearby:
                        if a>=x-1e-7:
                            b=cres_idx.get(r)
                            if b is not None:hit_others.update(b)
                    for _,r in junc_entries:
                        b=cres_idx.get(r)
                        if b is not None:hit_others.update(b)
                    if hit_others:
                        csets=coord._tick_coord_sets
                        for other in coord.claims:
                            if other==vehicle or other not in hit_others:continue
                            other_res=csets[other]
                            overlaps=[a for a,_,r in nearby if r in other_res and a>=x-1e-7]
                            if junc_entries:overlaps.extend(ja for ja,r in junc_entries if r in other_res)
                            if not overlaps:continue
                            if pieces is None:pieces=directed_pieces([SimpleNamespace(segments=slice_segments(route.segments,x,route.distance),length=route.length)])
                            _,other_routes,_=coord.claims[other]
                            if opposing(pieces,coord.claim_pieces(other,other_routes)) and not coord.ahead_of_claim(vehicle,[route],other,other_routes) and not coord._physically_blocks(vehicle,other):
                                boundary=min(overlaps)-1e-5
                                if boundary<limit:
                                    limit=boundary;self.last_denial[vehicle]=('opposing_approach',other)
            else:
                for other,(_,other_routes,_) in coord.claims.items():
                    if other==vehicle:continue
                    other_res=coord.active_claim_resources(other,other_routes)
                    overlaps=[a for a,_,r in nearby if r in other_res and a>=x-1e-7]
                    if junc_entries:overlaps.extend(ja for ja,r in junc_entries if r in other_res)
                    if not overlaps:continue
                    if pieces is None:pieces=directed_pieces([SimpleNamespace(segments=slice_segments(route.segments,x,route.distance),length=route.length)])
                    if opposing(pieces,coord.claim_pieces(other,other_routes)) and not coord.ahead_of_claim(vehicle,[route],other,other_routes) and not coord._physically_blocks(vehicle,other):
                        boundary=min(overlaps)-1e-5
                        if boundary<limit:
                            limit=boundary;self.last_denial[vehicle]=('opposing_approach',other)
        # If blocked by an opposing direction claim before entering our own
        # unentered direction claim, release our unentered claim so the
        # opposing train can clear without a symmetric hold-and-wait cycle.
        if vehicle in self.last_denial:
            reason,blocker=self.last_denial[vehicle]
            dropped=False
            kept=[]
            for c in self.claims:
                if c['vehicle']==vehicle and not c['entered'] and (
                    limit<c['section']['start']-1e-7
                    or (reason=='opposing_direction_reserved' and any(oc['vehicle']==blocker and oc['entered'] for oc in self.claims))
                ):
                    dropped=True;continue
                kept.append(c)
            if dropped:
                self.claims=kept
                if tick:self._begin_tick()
        for section in self.sections(route,task):
            if reach<section['start']-1e-7 or x>section['end']+1e-7 or limit<section['start']-1e-7:continue
            if any(c['vehicle']==vehicle and c['task'] is task and c['section'] is section for c in self.claims):continue
            blocked=False;blocker=None
            # A direction reservation and a terminal reservation use the same
            # first-granted priority. Neither may overrule an existing grant.
            if not tick:coord.cleanup()
            local_claims=[(v,routes,True) for v,(_,routes,_) in coord.claims.items()]
            local_claims += [(v,[r],False) for v,(_,r) in coord.exit_claims.items()]
            for other,routes,is_claim in local_claims:
                if other!=vehicle and not coord._physically_blocks(vehicle,other) and any(r.resources & section['resources'] for r in routes):
                    other_pieces=coord.claim_pieces(other,routes) if is_claim else coord.exit_pieces(other,routes[0])
                    if opposing(section['pieces'],other_pieces) or (section.get('twoway') and (p.parked(*routes[-1].end,vehicle=other) & section['resources']) and not coord.ahead_of_claim(vehicle,[route],other,routes)):
                        blocked=True;blocker=other;break
            for other in {p.owner[r] for r in section['resources'] & p.owner.keys() if p.owner[r]!=vehicle}:
                if blocked:break
                state=e.rolling.states.get(other)
                other_routes=[state['route']] if state else [r for phases in e.pending_routes.get(other,[]) for r in phases]
                if not other_routes or opposing(section['pieces'],directed_pieces(other_routes)):
                    blocked=True;blocker=other;break
                if coord._physically_blocks(vehicle,other):continue
                if section.get('twoway') and any(p.parked(*r.end,vehicle=other) & section['resources'] for r in other_routes) and not coord.ahead_of_claim(vehicle,[route],other,other_routes):
                    blocked=True;blocker=other;break
            if not blocked:
                moving=coord.opposing_moving_train(vehicle,section['pieces'],route_res=section['resources'])
                if moving is not None and not coord._physically_blocks(vehicle,moving):
                    blocked=True;blocker=moving
            if not blocked:
                for c in self.claims:
                    if c['vehicle']!=vehicle and (c['entered'] or not coord._physically_blocks(vehicle,c['vehicle'])):
                        cres,cpieces=self.active_claim(c)
                        if section['resources'] & cres and opposing(section['pieces'],cpieces):
                            blocked=True;blocker=c['vehicle'];break
            if blocked:
                if section['start']<limit:
                    limit=section['start'];self.last_denial[vehicle]=('opposing_direction_occupied',blocker)
            else:
                new_claim=dict(vehicle=vehicle,task=task,section=section,
                    entered=bool(p.held.get(vehicle,set()) & section['hold_resources']))
                self.claims.append(new_claim)
                if tick:self._tick_add_claim(new_claim)
        return limit
