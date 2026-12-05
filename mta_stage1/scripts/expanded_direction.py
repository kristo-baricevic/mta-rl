"""Protect opposing empty moves throughout a journey, including middle sections.

These are direction reservations, not whole-route occupancy locks. Normal
following remains governed by the existing braking and spacing protection.
"""
from expanded_rolling import window,junction_windows
from types import SimpleNamespace


class DirectionProtection:
    def __init__(self,engine,directions):
        self.e=engine;self.directions=directions;self.claims=[];self.last_denial={}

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
        for seg in route.segments:
            direction=1 if seg['to_m']>seg['from_m'] else -1
            allowed=self.directions.get(seg['part_id'])
            if allowed and direction not in allowed:
                entries=[a for r,(a,b) in route.spans.items() if r[0]=='cell' and r[1]==seg['part_id']
                         and b>=cursor-pad and a<=cursor+seg['length_m']+pad]
                start=max(0.,min([cursor-pad,*entries])-1e-5);end=min(route.distance,cursor+seg['length_m']+pad)
                # Stop before the complete junction, not inside its crossing.
                for a,b in junction_windows(route,start,end):
                    start=max(0.,min(start,a-1e-5));end=min(route.distance,max(end,b+1e-5))
                if spans and start<=spans[-1][1]:spans[-1]=(spans[-1][0],max(end,spans[-1][1]))
                else:spans.append((start,end))
            cursor+=seg['length_m']
        result=[]
        for start,end in spans:
            if end<=prefix.distance+1e-7 or start>=boundary-1e-7:continue
            local=SimpleNamespace(segments=slice_segments(route.segments,start,end),length=route.length)
            result.append(dict(start=start,end=end,resources={r for _,_,r in window(route,start,end)},pieces=directed_pieces([local])))
        route.opposing_sections=result
        return result

    def cleanup(self):
        kept=[]
        for claim in self.claims:
            occupied=bool(self.e.p.held.get(claim['vehicle'],set()) & claim['section']['resources'])
            claim['entered']|=occupied
            state=self.e.rolling.states.get(claim['vehicle'])
            pending=self.e.pending.get(claim['vehicle'],(None,))[0]
            same=(state and state['task'] is claim['task']) or pending is claim['task']
            if occupied or (not claim['entered'] and same):kept.append(claim)
        self.claims=kept

    def conflicting_claim(self,vehicle,routes):
        from expanded_coordination import directed_pieces,opposing
        self.cleanup();resources=set().union(*(r.resources for r in routes));pieces=directed_pieces(routes)
        for claim in self.claims:
            if claim['vehicle']!=vehicle and resources & claim['section']['resources'] and opposing(pieces,claim['section']['pieces']):
                return claim['vehicle']
        return None

    def limit(self,vehicle,task,route,x,reach):
        from expanded_coordination import directed_pieces,opposing,slice_segments
        self.cleanup();self.last_denial.pop(vehicle,None);e=self.e;p=e.p;limit=route.distance
        nearby=window(route,x,reach);pieces=None
        # Every train must respect a counterflow move that has already entered
        # or been authorized to enter. Test the remaining path only.
        for claim in self.claims:
            if claim['vehicle']==vehicle:continue
            overlaps=[a for a,_,r in nearby if r in claim['section']['resources']]
            if not overlaps:continue
            if pieces is None:pieces=directed_pieces([SimpleNamespace(segments=slice_segments(route.segments,x,route.distance),length=route.length)])
            if opposing(pieces,claim['section']['pieces']):
                boundary=min(overlaps)-1e-5
                if boundary<limit:
                    limit=boundary;self.last_denial[vehicle]=('opposing_direction_reserved',claim['vehicle'])
        for section in self.sections(route,task):
            if reach<section['start']-1e-7 or x>section['end']+1e-7:continue
            if any(c['vehicle']==vehicle and c['task'] is task and c['section'] is section for c in self.claims):continue
            blocked=False;blocker=None
            # A direction reservation and a terminal reservation use the same
            # first-granted priority. Neither may overrule an existing grant.
            e.coordinator.cleanup()
            local_claims=[(v,routes) for v,(_,routes,_) in e.coordinator.claims.items()]
            local_claims += [(v,[r]) for v,(_,r) in e.coordinator.exit_claims.items()]
            for other,routes in local_claims:
                if other!=vehicle and any(r.resources & section['resources'] for r in routes) and opposing(section['pieces'],directed_pieces(routes)):
                    blocked=True;blocker=other;break
            for other in {p.owner[r] for r in section['resources'] & p.owner.keys() if p.owner[r]!=vehicle}:
                if blocked:break
                state=e.rolling.states.get(other)
                other_routes=[state['route']] if state else [r for phases in e.pending_routes.get(other,[]) for r in phases]
                if not other_routes or opposing(section['pieces'],directed_pieces(other_routes)):
                    blocked=True;blocker=other;break
            if not blocked:
                for c in self.claims:
                    if c['vehicle']!=vehicle and section['resources'] & c['section']['resources'] and opposing(section['pieces'],c['section']['pieces']):
                        blocked=True;blocker=c['vehicle'];break
            if blocked:
                if section['start']<limit:
                    limit=section['start'];self.last_denial[vehicle]=('opposing_direction_occupied',blocker)
            else:self.claims.append(dict(vehicle=vehicle,task=task,section=section,
                entered=bool(p.held.get(vehicle,set()) & section['resources'])))
        return limit
