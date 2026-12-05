"""Geometry-backed prescribed journeys with direction retained at every stop."""
import math


def point_key(point):
    return point['part_id'],round(point['centre_m'],6),point['direction']


def follows_track_sequence(route,requirements):
    """Retain ordered source track constraints even without point coordinates.

    Several consecutive operating points may name the same continuous track.
    This checks track identity only; it does not claim a point's exact location.
    """
    parts=[s['part_id'] for s in route['segments']];index=0
    for allowed in requirements:
        while index<len(parts) and parts[index] not in allowed:index+=1
        if index==len(parts):return False
    return True


class PrescribedRoutes:
    def __init__(self,graph,direction_rules=None):
        self.graph=graph
        self.direction_rules=direction_rules
        self.cache={}

    def heading(self,point):
        part,x,sign=point_key(point)
        length=max(self.graph.cuts[part]);epsilon=min(.1,length/4)
        vector=self.graph.headings((part,max(0,x-epsilon)),(part,min(length,x+epsilon)))[0]
        return tuple(sign*v for v in vector)

    def direct(self,a,b,bound):
        key=(point_key(a),point_key(b),round(bound,6))
        if key in self.cache:return self.cache[key]
        part,x,direction=point_key(a);other,y,next_direction=point_key(b)
        if part==other:
            # A named continuous track is prescribed, not permission to leave
            # it for a shorter yard loop between these two points.
            if (direction!=next_direction or direction*(y-x)<0 or abs(y-x)>bound or
                    self.direction_rules and part in self.direction_rules and direction not in self.direction_rules[part]):
                route=None
            else:
                route=dict(length_m=abs(y-x),segments=[dict(part_id=part,from_m=x,to_m=y,length_m=abs(y-x))] if x!=y else [],contacts=[])
        else:
            route=self.graph.route(part,x,other,y,max_distance_m=bound,
                                   initial_heading=self.heading(a),final_heading=self.heading(b),direction_rules=self.direction_rules)
        self.cache[key]=route
        return route

    def connect(self,a,b,controls,bound):
        if not math.isfinite(bound) or bound<0:raise ValueError('Finite nonnegative movement bound required')
        layers=[[a],*controls,[b]]
        result=self.solve(layers,[bound]*(len(layers)-1),total_bound=bound)
        if result is None:return None
        return dict(length_m=result['length_m'],segments=[s for leg in result['legs'] for s in leg['segments']],
                    contacts=[c for leg in result['legs'] for c in leg['contacts']],control_points=result['points'][1:-1])

    def solve(self,layers,bounds,controls=None,total_bound=math.inf,track_constraints=None):
        if len(layers)<2 or len(bounds)!=len(layers)-1:raise ValueError('One bound per prescribed leg required')
        if any(not layer for layer in layers):return None
        controls=controls or [[] for _ in bounds]
        if len(controls)!=len(bounds):raise ValueError('One control-point sequence per leg required')
        track_constraints=track_constraints or [[] for _ in bounds]
        if len(track_constraints)!=len(bounds):raise ValueError('One track sequence per leg required')
        states={point_key(p):(0.,[p],[]) for p in layers[0]}
        for index,layer in enumerate(layers[1:]):
            following={}
            for candidate in sorted(layer,key=point_key):
                best=None
                for cost,points,legs in states.values():
                    bound=min(bounds[index],total_bound-cost)
                    if bound<0:continue
                    route=(self.connect(points[-1],candidate,controls[index],bound) if controls[index]
                           else self.direct(points[-1],candidate,bound))
                    if route is None:continue
                    if not follows_track_sequence(route,track_constraints[index]):continue
                    choice=(cost+route['length_m'],points+[candidate],legs+[route])
                    if best is None or (choice[0],tuple(map(point_key,choice[1])))<(best[0],tuple(map(point_key,best[1]))):best=choice
                if best is not None:following[point_key(candidate)]=best
            states=following
            if not states:return None
        cost,points,legs=min(states.values(),key=lambda r:(r[0],tuple(map(point_key,r[1]))))
        return dict(length_m=cost,points=points,legs=legs)
