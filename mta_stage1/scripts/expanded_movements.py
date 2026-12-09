"""Explicit empty movements and finite parking on existing track geometry.

Reversal permission is supplied by the caller from documented terminal/storage
locations. Geometry alone never grants it. The frozen L engine is unchanged.
"""
from collections import defaultdict
import heapq
import math
import copy
from prescribed_routes import PrescribedRoutes,point_key


def reverse_movement(movement):
    result=copy.deepcopy(movement);phases=[];pause=0.;position=None
    for p in reversed(movement['phases']):
        phase=dict(segments=[dict(s,from_m=s['to_m'],to_m=s['from_m']) for s in reversed(p['segments'])],
            contacts=[dict(from_part=c['to_part'],from_m=c['to_m'],to_part=c['from_part'],to_m=c['from_m'])
                      for c in reversed(p['contacts'])],pause_before_s=pause,reverse_before=position is not None)
        if position is not None:phase['reversal_position']=position
        if phase['segments'] or phase['contacts'] or position is not None:phases.append(phase)
        pause=p['pause_before_s'];position=p.get('reversal_position') if p['reverse_before'] else None
    if position is not None:
        phases.append(dict(segments=[],contacts=[],pause_before_s=pause,reverse_before=True,reversal_position=position))
    result['phases']=phases or [dict(segments=[],contacts=[],pause_before_s=0.,reverse_before=False)]
    return result


def clear_position(graph,part,x,train_length,margin):
    if not math.isfinite(train_length) or train_length<=0 or not math.isfinite(margin) or margin<0:
        raise ValueError('Invalid train clearance settings')
    if part not in graph.cuts or not math.isfinite(x):return False
    half=train_length/2;pad=margin/2;length=max(graph.cuts[part])
    if x-half < -1e-5 or x+half > length+1e-5:return False
    return all(abs(x-cut)>=half+pad-1e-5 for cut in graph.cuts[part] if 1e-5<cut<length-1e-5)


def parking_positions(graph,parts,*,train_length,margin):
    if not math.isfinite(train_length) or train_length<=0 or not math.isfinite(margin) or margin<0:
        raise ValueError('Invalid train clearance settings')
    slots=[];pitch=train_length+margin
    for part in sorted(set(parts)):
        cuts=sorted(graph.cuts[part])
        for lo,hi in zip(cuts,cuts[1:]):
            count=math.floor((hi-lo+1e-6)/pitch)
            for i in range(count):
                centre=lo+pitch*(i+.5)
                if not clear_position(graph,part,centre,train_length,margin):raise AssertionError('Invalid slot')
                slots.append(dict(id=f'{part}:slot{len(slots):04d}',part_id=part,centre_m=centre,
                                  max_train_length_m=train_length,protected_from_m=centre-pitch/2,
                                  protected_to_m=centre+pitch/2))
    return slots


def reversal_positions(graph,barriers,*,train_length,margin):
    half=train_length/2;pad=margin/2;points=set();by_part=defaultdict(set)
    for p,x in barriers:by_part[p].add(x)
    for part,cuts in graph.cuts.items():
        length=max(cuts);ordered=sorted(set(cuts)|by_part[part])
        for a,b in zip(ordered,ordered[1:]):
            lo=a+half+(pad if a>1e-5 else 0)
            hi=b-half-(pad if b<length-1e-5 else 0)
            if lo<=hi+1e-6:
                for x in (lo,hi):
                    if clear_position(graph,part,x,train_length,margin):points.add((part,round(x,6)))
    return points


class MovementPlanner:
    def __init__(self,graph,barriers=(),direction_rules=None,bidirectional_intervals=None):
        self.graph=graph;self.heading=PrescribedRoutes(graph).heading
        self.barriers={self.node(p,x) for p,x in barriers}
        self.direction_rules=direction_rules or {};self.bidirectional_intervals=bidirectional_intervals or {}

    @staticmethod
    def node(part,x):return part,round(x,6)

    def adjacency(self,points):
        cuts={p:set(v) for p,v in self.graph.cuts.items()};adj=defaultdict(list)
        boundaries=[self.node(p,x) for p,spans in self.bidirectional_intervals.items() for span in spans for x in span]
        for p,x in [*points,*self.barriers,*boundaries]:
            if p not in cuts or not math.isfinite(x) or not 0<=x<=max(cuts[p]):raise ValueError('Invalid track position')
            cuts[p].add(x)
        for node,edges in self.graph.adj.items():
            adj[node].extend((other,0.) for other,cost in edges if cost==0)
        for p,positions in cuts.items():
            ordered=sorted(positions)
            for x,y in zip(ordered,ordered[1:]):
                adj[p,x].append(((p,y),y-x));adj[p,y].append(((p,x),y-x))
        return adj

    def route(self,start,end,reversals,*,train_length,margin,preparation_s=120,max_distance_m=math.inf,corridor=None,reversal_penalty_m=0.0,contact_penalty_m=0.0):
        return self.routes(start,{'end':end},reversals,train_length=train_length,margin=margin,
                           preparation_s=preparation_s,max_distance_m=max_distance_m,corridor=corridor,
                           reversal_penalty_m=reversal_penalty_m,contact_penalty_m=contact_penalty_m)['end']

    def routes(self,start,ends,reversals,*,train_length,margin,preparation_s=120,max_distance_m=math.inf,corridor=None,reversal_penalty_m=0.0,contact_penalty_m=0.0):
        if not math.isfinite(preparation_s) or preparation_s<0:raise ValueError('Invalid preparation time')
        if math.isnan(max_distance_m) or max_distance_m<0:raise ValueError('Invalid distance bound')
        turns={self.node(p,x) for p,x in reversals}
        if any(not clear_position(self.graph,p,x,train_length,margin) for p,x in turns):
            raise ValueError('Reversal position lacks full-train clearance')
        a=self.node(start['part_id'],start['centre_m']);targets=defaultdict(list)
        for key,end in sorted(ends.items()):targets[self.node(end['part_id'],end['centre_m'])].append((key,self.heading(end)))
        points = [a,*targets,*turns]
        if corridor is not None:
            points.extend(corridor.boundaries())
        adj=self.adjacency(points)
        required = corridor.required_edges(adj) if corridor is not None else ()
        initial=(a,self.heading(start),0)
        distance={initial:(0.,0.,0)};previous={};pending=[(0.,0.,0,0,initial)];serial=0;finals={}
        while pending:
            s,d,n,_,state=heapq.heappop(pending);node,heading,progress=state
            if (s,d,n)!=distance[state]:continue
            for key,target in targets.get(node,()):
                if progress==len(required) and key not in finals and sum(x*y for x,y in zip(heading,target))>0:finals[key]=state
            if len(finals)==len(ends):break
            if node in self.barriers:continue
            options=[]
            if node in turns:options.append(((node,tuple(-x for x in heading),progress),0.,1,'reverse'))
            for other,cost in adj[node]:
                next_heading=heading
                if cost>1e-5:
                    sign=1 if other[1]>node[1] else -1
                    if node[0] in self.direction_rules and sign not in self.direction_rules[node[0]]:
                        lo,hi=sorted((node[1],other[1]))
                        if not any(a<=lo+1e-5 and hi<=b+1e-5 for a,b in self.bidirectional_intervals.get(node[0],())):continue
                    outgoing,incoming=self.graph.headings(node,other)
                    if sum(x*y for x,y in zip(heading,outgoing))<=0:continue
                    next_heading=incoming
                next_progress = progress
                if cost and corridor is not None and not corridor.inside(node,other):
                    if progress == len(required) or required[progress] != (node,other):
                        continue
                    next_progress += 1
                options.append(((other,next_heading,next_progress),cost,0,'move' if cost else 'contact'))
            for following,cost,reverse,kind in options:
                penalty=reversal_penalty_m if reverse else (contact_penalty_m if kind=='contact' else 0.0)
                candidate=(s+cost+penalty,d+cost,n+reverse)
                if candidate[1]>max_distance_m or candidate>=distance.get(following,(math.inf,math.inf,math.inf)):continue
                distance[following]=candidate;previous[following]=(state,kind);serial+=1
                heapq.heappush(pending,(*candidate,serial,following))
        return {key:self.reconstruct(initial,finals[key],previous,distance,preparation_s) if key in finals else None for key in ends}

    @staticmethod
    def reconstruct(initial,final,previous,distance,preparation_s):
        actions=[];state=final
        while state!=initial:
            prior,kind=previous[state];actions.append((kind,prior[0],state[0]));state=prior
        phases=[dict(segments=[],contacts=[],pause_before_s=0.,reverse_before=False)]
        for kind,p,q in reversed(actions):
            if kind=='reverse':
                if not phases[-1]['segments'] and not phases[-1]['contacts'] and not phases[-1]['reverse_before']:
                    phase=phases[-1]
                else:
                    phase=dict(segments=[],contacts=[]);phases.append(phase)
                phase.update(pause_before_s=preparation_s,reverse_before=True,reversal_position=dict(part_id=p[0],centre_m=p[1]))
            elif kind=='contact':phases[-1]['contacts'].append(dict(from_part=p[0],from_m=p[1],to_part=q[0],to_m=q[1]))
            else:
                rows=phases[-1]['segments']
                if rows and rows[-1]['part_id']==p[0] and rows[-1]['to_m']==p[1]:
                    rows[-1]['to_m']=q[1];rows[-1]['length_m']=abs(rows[-1]['from_m']-q[1])
                else:rows.append(dict(part_id=p[0],from_m=p[1],to_m=q[1],length_m=abs(q[1]-p[1])))
        return dict(phases=phases,length_m=distance[final][1],reversals=distance[final][2],
                    operating_basis='approved_research_movement',physical_execution_verified=False)
