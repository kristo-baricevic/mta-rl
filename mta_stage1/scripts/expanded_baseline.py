"""Expanded physical services on the existing Engine and RailEnvironment.

Uses fixed dated trips, finite initial vehicles, prescribed paths and parking.
The frozen L adapter is embedded with its existing motion and terminal rules.
"""
import argparse
import math
from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path
import time
import pyarrow as pa
import pyarrow.parquet as pq
import shapely
from physical_core import Protection,Task
from expanded_connectors import ContactGraph
from expanded_operating import load_profiles
from expanded_motion import time_movement
from expanded_protection import contact_groups,parking_boundaries
from expanded_rolling import ExpandedRolling
from run_physical_baseline import LBaseline
from rail_environment import RailEnvironment
from controller_interface import FollowTimetable
from expanded_diagnostics import WaitTrace,snapshot
from expanded_coordination import ExpandedCoordinator,directed_pieces,opposing
from physical_core import Route
from terminal_control import advance_route
from background_services import BackgroundBoundaryManager

ROOT=Path(__file__).resolve().parents[1]


def initial_put_in_start(now,departure,planning,minimum_stop,advance=0.):
    if not math.isfinite(advance) or advance<0:
        raise ValueError('Initial dispatch advance must be finite and nonnegative')
    return max(now,departure-planning-minimum_stop-advance)


def movement_finish(phases, start):
    """Estimate when a prescribed terminal move has completed from a start time."""
    return start + sum(phase.get('pause_before_s', 0.) + phase['motion_seconds'] for phase in phases)


def compare_inwood_entry_times(request_time, storage_phases, storage_start,
                               direct_phases, direct_start):
    """Return the earlier next-train entry option using complete prescribed moves."""
    storage_entry=movement_finish(storage_phases,storage_start)
    direct_entry=movement_finish(direct_phases,direct_start)
    storage_entry=max(request_time,storage_entry)
    direct_entry=max(request_time,direct_entry)
    if direct_entry+1e-7>=storage_entry:return None
    return dict(reason='next train can enter sooner after direct turn',
        next_inbound_request_s=request_time,direct_entry_s=direct_entry,storage_entry_s=storage_entry)


class MovementLibrary:
    def __init__(self,timings,config):
        manifest=json.loads((timings/'manifest.json').read_text());self.source=Path(manifest['source_directory'])
        self.switches=set(manifest['switch_parts']);self.index={r['id']:r for r in pq.read_table(timings/'timings.parquet').to_pylist()}
        self.op={r['name']:r['value'] for r in config['operating']}
        self.classes={c:{p['name']:p['value'] for p in r['parameters']} for c,r in config['classes'].items()}

    @lru_cache(maxsize=16)
    def file(self,name):return {r['id']:r for r in json.loads((self.source/name).read_text())}

    @lru_cache(maxsize=256)
    def get(self,key):
        info=self.index[key];row=self.file(info['file'])[key];p=self.classes[row['vehicle_class']]
        result=time_movement(row,self.switches,p['length'],self.op['mainline_speed_cap'],self.op['switch_speed_cap']*.44704,
            p['acceleration'],p['braking'],minimum_preparation_s=self.op['terminal_preparation'] if row['kind']=='reposition' else 0,
            minimum_initial_pause_s=self.op['minimum_station_stop'] if row['kind'] in ('lay_up','reposition') else 0)
        if result['planning_seconds']!=info['planning_seconds']:raise ValueError('Movement timings must be rebuilt before running the simulator')
        return result


class ExpandedBaseline:
    def __init__(self,fleet,paths,timings,departures,storage,diagnostic_seconds=None,arrivals=None,background=None):
        self.plan=json.loads((fleet/'fleet_plan.json').read_text());self.start=self.plan['scoring_start_s']
        self.end=self.plan['service_end_s'];self.cutoff=self.plan['finish_cutoff_s'];self.diagnostic_seconds=diagnostic_seconds
        if diagnostic_seconds is not None:self.cutoff=self.plan['setup_s']+diagnostic_seconds
        self.base=LBaseline('calibrated_service',(self.end-self.start)/3600);self.engine=self.base.engine
        self.config=load_profiles();self.library=MovementLibrary(timings,self.config)
        self.op=self.library.op;self.classes=self.library.classes
        self.trips={t['id']:t for t in pq.read_table(fleet/'trips.parquet').to_pylist()}
        self.assignments={a['trip_id']:a for a in self.plan['assignments']}
        self.duties=defaultdict(list)
        for a in self.plan['assignments']:self.duties[a['vehicle_id']].append(a)
        self.slots={s['id']:s for s in json.loads((fleet/'initial_position_candidates.json').read_text())}
        self.initial={v['vehicle_id']:v for v in self.plan['initial_vehicles']}
        self.departures={r['id']:r for r in json.loads((departures/'candidates.json').read_text())}
        self.arrival_variants={}
        if arrivals is not None:
            for r in json.loads((Path(arrivals)/'arrivals.json').read_text()):
                self.arrival_variants[(r['arrival_pattern'],r['departure_movement_id'])]=r
        self.background_patterns={};self.background_trips=[];self.background_vehicles=set()
        if background is not None:
            bg_dir=Path(background)
            self.background_patterns=json.loads((bg_dir/'patterns.json').read_text())
            self.background_trips=json.loads((bg_dir/'trips.json').read_text())
            self.background_vehicles={r['vehicle_id'] for r in self.background_trips}
        self.between={r['next_trip_id']:r for r in json.loads((storage/'between_trips.json').read_text())}
        self.final={r['vehicle_id']:r for r in json.loads((storage/'final_storage.json').read_text())}
        if any(r['mode']!='storage' for r in self.final.values()):raise ValueError('Unresolved final parking')
        self.patterns={p.stem:json.loads(p.read_text()) for p in paths.glob('p_*.json')}
        self.service_legs={}
        for name,pattern in self.patterns.items():
            cls=self.config['service_classes'][pattern['service']];params=self.classes[cls]
            self.service_legs[name]=[time_movement(dict(phases=[dict(segments=leg['segments'])]),self.library.switches,
                params['length'],self.op['mainline_speed_cap'],self.op['switch_speed_cap']*.44704,
                params['acceleration'],params['braking'])['phases'][0] for leg in pattern['chosen']['legs']]
        graph=ContactGraph({r['part_id']:shapely.from_wkb(r['wkb_native']) for r in pq.read_table(ROOT/'data/all_track_parts.parquet').to_pylist()})
        old=self.engine.p;l_parts=set(old.lengths);lengths={p:max(c) for p,c in graph.cuts.items()}|old.lengths
        groups={k:g for k,g in contact_groups(graph,self.library.switches).items() if not (set(g['parts'])|set(g['mainline_intervals_m']))&l_parts}
        groups.update(old.groups)
        vehicle_lengths={v:old.length for v in self.base.initial}
        vehicle_lengths.update({v:self.classes[row['vehicle_class']]['length'] for v,row in self.initial.items()})
        vehicle_lengths.update({r['vehicle_id']:self.classes[r['vehicle_class']]['length'] for r in self.background_trips})
        expanded_all=set(self.initial)|self.background_vehicles
        self.engine.p=Protection(lengths,groups,length=old.length,margin=old.margin,cell=old.cell,vehicle_lengths=vehicle_lengths,
            cell_boundaries=parking_boundaries(lengths,list(self.slots.values()),self.op['protection_margin'],
                junctions={p:cuts for p,cuts in graph.cuts.items() if p not in l_parts}),path_local_margin=expanded_all)
        self.engine.p.now=self.engine.now
        self.engine.vehicle_kinematics={v:dict(acceleration=1.,braking=1.1) for v in self.base.initial}
        self.engine.vehicle_kinematics.update({v:{k:self.classes[row['vehicle_class']][k] for k in ('acceleration','braking')} for v,row in self.initial.items()})
        self.engine.vehicle_kinematics.update({r['vehicle_id']:{k:self.classes[r['vehicle_class']][k] for k in ('acceleration','braking')} for r in self.background_trips})
        self.engine.rolling=ExpandedRolling(self.engine,self.engine.rolling.parts,expanded_all)
        platforms=defaultdict(set);directions=defaultdict(set);traffic_directions=defaultdict(set)
        for pattern in self.patterns.values():
            for point in pattern['chosen']['points']:
                platforms[point['part_id']].add(point['centre_m']);directions[point['part_id']].add(point['direction'])
            for leg in pattern['chosen']['legs']:
                for segment in leg['segments']:
                    traffic_directions[segment['part_id']].add(1 if segment['to_m']>segment['from_m'] else -1)
        for bg_pat in self.background_patterns.values():
            if bg_pat['variant']=='H_roundtrip':
                for leg in bg_pat['outbound_legs']+bg_pat['return_legs']:
                    for segment in leg['segments']:
                        traffic_directions[segment['part_id']].add(1 if segment['to_m']>segment['from_m'] else -1)
            else:
                for leg in bg_pat['legs']:
                    for segment in leg['segments']:
                        traffic_directions[segment['part_id']].add(1 if segment['to_m']>segment['from_m'] else -1)
        reversal_spans=defaultdict(list)
        max_len=max((c['length'] for c in self.classes.values()),default=self.engine.p.length)
        rev_pad=max_len/2+self.op['protection_margin']/2
        for dep in self.departures.values():
            for phase in dep['first_leg']['phases']:
                for segment in phase['segments']:
                    sign=1 if segment['to_m']>segment['from_m'] else -1
                    allowed=traffic_directions.get(segment['part_id'])
                    if allowed and sign not in allowed:
                        lo,hi=sorted((segment['from_m'],segment['to_m']))
                        reversal_spans[segment['part_id']].append((lo-rev_pad,hi+rev_pad))
        for arr in self.arrival_variants.values():
            for phase in arr['final_leg']['phases']:
                for segment in phase['segments']:
                    sign=1 if segment['to_m']>segment['from_m'] else -1
                    allowed=traffic_directions.get(segment['part_id'])
                    if allowed and sign not in allowed:
                        lo,hi=sorted((segment['from_m'],segment['to_m']))
                        reversal_spans[segment['part_id']].append((lo-rev_pad,hi+rev_pad))
        if 'H_roundtrip' in self.background_patterns:
            h_pat=self.background_patterns['H_roundtrip']
            for phase in (h_pat['pull_out'],h_pat['return_direct_first_leg'],h_pat['outbound_alt_final_leg']):
                for segment in phase['segments']:
                    sign=1 if segment['to_m']>segment['from_m'] else -1
                    allowed=traffic_directions.get(segment['part_id'])
                    if allowed and sign not in allowed:
                        lo,hi=sorted((segment['from_m'],segment['to_m']))
                        reversal_spans[segment['part_id']].append((lo-rev_pad,hi+rev_pad))
        # Include counterflow stretches of used yard put_in / lay_up moves so
        # one-way trains do not creep behind reversing storage entries and empty
        # approaches do not stage on top of counterflow yard-exit throats.
        used_empty_keys=set()
        for a in self.plan['assignments']:
            if a['movement_id'] in self.library.index:used_empty_keys.add(a['movement_id'])
        for r in self.between.values():
            if r.get('entry_id'):used_empty_keys.add(r['entry_id'])
            if r.get('exit_id'):used_empty_keys.add(r['exit_id'])
        for r in self.final.values():
            if r.get('entry_id'):used_empty_keys.add(r['entry_id'])
        empty_directions=defaultdict(set)
        for key in sorted(used_empty_keys):
            info=self.library.index[key]
            row=self.library.file(info['file'])[key]
            for phase in row['phases']:
                for segment in phase['segments']:
                    sign=1 if segment['to_m']>segment['from_m'] else -1
                    empty_directions[segment['part_id']].add(sign)
                    allowed=traffic_directions.get(segment['part_id'])
                    if allowed and sign not in allowed:
                        lo,hi=sorted((segment['from_m'],segment['to_m']))
                        reversal_spans[segment['part_id']].append((lo-rev_pad,hi+rev_pad))
        # Non-service tracks used in both directions by empty moves (e.g. Culver
        # middle track IND-B-3/4) still need bidirectional direction protection.
        for part,dirs in empty_directions.items():
            if part not in traffic_directions and len(dirs)>1:
                traffic_directions[part]=dirs
        self.slot_putins=defaultdict(list)
        for mid,info in self.library.index.items():
            if info['kind']=='put_in' and info.get('from_slot'):
                self.slot_putins[info['from_slot']].append(mid)
        self.class_rep_vehicle={}
        for v,row in self.initial.items():
            self.class_rep_vehicle.setdefault(row['vehicle_class'],v)
        self._slot_exit_resources_cache={}
        # Platforms immediately after a two-way track merge onto a one-way track
        # must stay clear of staged empty moves so peak express trains can drain.
        twoway_exit_platforms=defaultdict(set)
        for legs in self.service_legs.values():
            for leg in legs:
                segs=leg['segments']
                last=segs[-1]
                if len(traffic_directions.get(last['part_id'],()))==1 and any(len(traffic_directions.get(s['part_id'],()))>1 for s in segs[:-1]):
                    twoway_exit_platforms[last['part_id']].add(last['to_m'])
        self.engine.coordinator=ExpandedCoordinator(self.engine,expanded_all,self.engine.coordinator,platforms,directions,traffic_directions,reversal_spans={k:sorted(set(v)) for k,v in reversal_spans.items()},twoway_exit_platforms={k:sorted(v) for k,v in twoway_exit_platforms.items()})
        self.boundary_manager=None
        if self.background_trips:
            self.boundary_manager=BackgroundBoundaryManager(self.engine,self.background_patterns,self.background_trips,
                minimum_stop_s=self.op['minimum_station_stop'],terminal_prep_s=self.op['terminal_preparation'])
            self.engine.boundary_manager=self.boundary_manager
        self.records=self.base.records;self.stops=self.base.stops;self.empty=self.base.empty
        self.passenger_bridge=None
        self.prepared_movements={}
        self.inwood_turns=[]
        self.second_berth_arrivals=0
        self.inwood_requests=[]
        self.wait_trace=WaitTrace()
        for tid,trip in self.trips.items():
            self.records[tid]=dict(instance_id=tid,vehicle_id=self.assignments[tid]['vehicle_id'],service=trip['service'],
                requested_departure_s=trip['stops'][0]['departure_s'],requested_arrival_s=trip['stops'][-1]['arrival_s'],
                departure_s=None,arrival_s=None,origin=trip['stops'][0]['platform'],destination=trip['stops'][-1]['platform'])
            stops=trip['stops']
            if stops[-1]['platform']=='A02N':
                self.inwood_requests.append((stops[-2]['departure_s'],tid,'arrival_s'))
            if stops[0]['platform']=='A02S':
                # Include the assigned yard exit or direct turn before departure.
                parking=self.between.get(tid,{})
                key=parking.get('exit_id') or self.assignments[tid]['movement_id']
                lead=self.library.index.get(key,{}).get('planning_seconds',self.op['terminal_preparation'])
                self.inwood_requests.append((stops[0]['departure_s']-lead-self.op['minimum_station_stop']
                    -parking.get('exit_dispatch_advance_s',self.assignments[tid].get('initial_dispatch_advance_s',0.)),tid,'departure_s'))
        self.inwood_requests.sort()

    def inwood_turn(self, trip, following, arrival):
        departure=self.departures.get(following['movement_id'])
        if not departure or departure['physical_berth_source']!='A02N' or departure['gtfs_departure_platform']!='A02S':
            return None
        if self.between[following['trip_id']]['mode']!='via_storage':
            return None
        endpoint=self.service_legs[trip['pattern_id']][-1]['segments'][-1]
        berth=departure['departure_position']
        if endpoint['part_id']!=berth['part_id'] or abs(endpoint['to_m']-berth['centre_m'])>1e-5:
            return None
        outbound=following['trip_id']
        first=self.records[outbound]['requested_departure_s']
        next_inbound=next(((when,tid) for when,tid,event in self.inwood_requests
            if event=='arrival_s' and tid!=trip['id'] and self.records[tid][event] is None),None)
        if next_inbound is None:return None
        _,next_id=next_inbound
        request_time=self.inwood_request_time(next_id,arrival)
        if request_time is None:return None
        storage_phases=self.library.get(self.between[outbound]['entry_id'])['phases']
        direct_phases=departure['first_leg']['phases']
        direct_start=max(arrival+departure['preparation_seconds'],first)
        decision=compare_inwood_entry_times(request_time,storage_phases,arrival,
                                            direct_phases,direct_start)
        return dict(decision,next_inbound_trip=next_id) if decision else None

    def inwood_request_time(self, trip_id, now):
        """Estimate when the next inbound train can reach its Inwood approach."""
        record=self.records[trip_id];vehicle=record['vehicle_id'];trip=self.trips[trip_id]
        pattern=self.service_legs[trip['pattern_id']];last=len(pattern)-1
        task=None;state=None
        moving=self.engine.rolling.states.get(vehicle)
        if moving and moving['task'].label.startswith('service:'+trip_id+':'):
            task=moving['task'];state=moving
        elif vehicle in self.engine.pending:
            candidate=self.engine.pending[vehicle][0]
            if candidate.label.startswith('service:'+trip_id+':'):task=candidate
        if task is None:return None
        current=int(task.label.rsplit(':',1)[1])
        if current>last:return None
        if current==last:return now if state else max(now,task.earliest)
        if state:
            route=state['route'];x=state['x'];speed=state['speed'];elapsed=0.
            acceleration,braking=self.engine.kinematics(vehicle)
            fraction=state['fraction']
            while route.distance-x>1e-6 and elapsed<3600:
                distance,speed,_=advance_route(route.segments,x,speed,fraction,1.,acceleration,braking)
                if distance<1e-9:return None
                x+=distance;elapsed+=1.
            if route.distance-x>1e-6:return None
            ready=now+elapsed
        else:
            ready=max(now,task.earliest)+pattern[current]['motion_seconds']
        stops=trip['stops']
        for index in range(current+1,last+1):
            ready=max(ready+self.op['minimum_station_stop'],stops[index]['departure_s'])
            if index==last:return ready
            ready+=pattern[index]['motion_seconds']
        return None

    def move(self,vehicle,key,earliest=None,inwood_yard_exit=False):
        e=self.engine;row=self.library.get(key);ready=max(e.now,e.now if earliest is None else earliest)
        prepared=self.prepared_movements.pop(vehicle,None)
        offset=prepared[1] if prepared and prepared[0]==key else 0
        if not offset:e.coordinator.begin(vehicle,row['phases'])
        if inwood_yard_exit and ':IND-AT-' in key:
            first_motion = next(i for i, phase in enumerate(row['phases']) if phase['segments'])
            ready_at = ready + sum(p.get('pause_before_s', 0.) for p in row['phases'][:first_motion+1])
            e.coordinator.inwood_exits[vehicle] = ready_at
        for index,phase in enumerate(row['phases']):
            e.coordinator.phase(vehicle,index+offset)
            ready+=phase.get('pause_before_s',0.)
            if not phase['segments']:continue
            result=yield Task('expanded_empty:'+key,[[dict(phase,pause_before_s=0)]],ready,pace_to_target=False)
            self.empty.append(dict(vehicle_id=vehicle,movement=key,start_s=result['start_s'],end_s=result['end_s']))
            ready=e.now
        e.coordinator.end(vehicle)
        e.coordinator.inwood_exits.pop(vehicle, None)
        return ready

    def reversible_corridor_entry(self, legs, index, phase):
        """If leg `index` enters a multi-stop two-way corridor from another track, return (part, lo, hi, sign)."""
        segs = phase['segments']
        if not segs:
            return None
        start_part = segs[0]['part_id']
        end_part = segs[-1]['part_id']
        if start_part == end_part:
            return None
        tdirs = self.engine.coordinator.direction_protection.directions
        if len(tdirs.get(end_part, ())) <= 1:
            return None
        # Look ahead across consecutive legs that stay on `end_part` to find
        # whether this trip commits to traveling a multi-stop reversible corridor.
        lo = min(segs[-1]['from_m'], segs[-1]['to_m'])
        hi = max(segs[-1]['from_m'], segs[-1]['to_m'])
        sign = None
        for j in range(index + 1, len(legs)):
            nxt = legs[j]['segments']
            if not nxt or nxt[0]['part_id'] != end_part:
                break
            s0 = nxt[0]
            if abs(s0['to_m'] - s0['from_m']) > 1e-6:
                seg_sign = 1 if s0['to_m'] > s0['from_m'] else -1
                if sign is None:
                    sign = seg_sign
                elif seg_sign != sign:
                    break
            lo = min(lo, s0['from_m'], s0['to_m'])
            hi = max(hi, s0['from_m'], s0['to_m'])
            if nxt[-1]['part_id'] != end_part:
                break
        if sign is None:
            return None
        return (end_part, lo, hi, sign)

    def slot_exit_resources(self, slot_id, vehicle):
        """Union of protection resources used by any put_in exit from slot_id."""
        res = self._slot_exit_resources_cache.get(slot_id)
        if res is None:
            res = set()
            for mid in self.slot_putins.get(slot_id, ()):
                info = self.library.index[mid]
                rep = self.class_rep_vehicle.get(info.get('vehicle_class'), vehicle)
                row = self.library.file(info['file'])[mid]
                for ph in row['phases']:
                    if ph['segments']:
                        res.update(Route(ph['segments'], self.engine.p, rep).resources)
            self._slot_exit_resources_cache[slot_id] = res
        return res

    def terminal_prepare_at(self, vehicle, trip, legs, next_key, is_storage=False):
        """Choose when a terminal arrival must be coupled with its next empty move.

        Storage entries and backward-reversing turnarounds stay coupled whenever
        the arriving train's parked berth could block a parked occupant's exit
        out of the same dead-end yard slot or reversal track. Dedicated one-way
        arrival platforms that do not overlap any exit from the target storage
        slot do not need premature multi-stop yard locking. Direct forward-exit
        loops/relays and pause-only turns do not need premature coupling. When
        coupled, hold two stops back only if the turnaround actually overlaps
        the penultimate stop berth.
        """
        if not next_key or not legs:
            return None
        rows = trip['stops']
        if len(rows) >= 2 and (trip['service'], rows[-2]['platform'], rows[-1]['platform']) == ('A', 'A03N', 'A02N'):
            return max(0, len(legs) - 2)
        mv_phases = [ph for ph in self.library.get(next_key)['phases'] if ph['segments']]
        if not mv_phases:
            return None
        p = self.engine.p
        arrival_route = Route(legs[-1]['segments'], p, vehicle)
        mv_routes = [Route(ph['segments'], p, vehicle) for ph in mv_phases]
        end_seg = legs[-1]['segments'][-1]
        end_sign = 1 if end_seg['to_m'] > end_seg['from_m'] else -1
        end_oneway = self.engine.coordinator.direction_protection.directions.get(end_seg['part_id']) == {end_sign}
        if len(legs) >= 2:
            penult_end = Route(legs[-2]['segments'], p, vehicle).end
            penult_berth = p.parked(*penult_end, vehicle=vehicle)
            mv_res = set().union(*(r.resources for r in mv_routes))
            if penult_berth & mv_res:
                return len(legs) - 2
        if not is_storage and end_oneway and not opposing(directed_pieces([arrival_route]), directed_pieces(mv_routes)):
            return None
        if is_storage and end_oneway and ':storage:' in next_key:
            slot_id = next_key.split(':storage:', 1)[1]
            arrival_berth = p.parked(*arrival_route.end, vehicle=vehicle)
            if not (arrival_berth & self.slot_exit_resources(slot_id, vehicle)):
                return None
        return len(legs) - 1

    def program(self,vehicle):
        e=self.engine;ready=e.now;duties=self.duties[vehicle];turn_reason=None;on_departure_berth=False
        for number,assignment in enumerate(duties):
            tid=assignment['trip_id'];trip=self.trips[tid];rows=trip['stops'];first=rows[0]['departure_s'];override=None
            inwood_departure = trip['service']=='A' and rows[0]['platform']=='A02S'
            if number==0:
                key=assignment['movement_id']
                if key.startswith('initial-terminal:'):ready=e.now+self.op['terminal_preparation']
                else:ready=yield from self.move(vehicle,key,initial_put_in_start(e.now,first,self.library.index[key]['planning_seconds'],self.op['minimum_station_stop'],assignment.get('initial_dispatch_advance_s',0.)),inwood_yard_exit=inwood_departure)
            else:
                parking=self.between[tid]
                if on_departure_berth:
                    prep=self.departures[assignment['movement_id']]['preparation_seconds']
                    ready=e.now+prep
                    if turn_reason:
                        self.inwood_turns.append(dict(vehicle=vehicle,incoming=duties[number-1]['trip_id'],
                            outgoing=tid,arrival_s=e.now,scheduled_departure_s=first,berth='departure_berth',**turn_reason))
                        turn_reason=None
                    on_departure_berth=False
                elif turn_reason:
                    override=self.departures[assignment['movement_id']]
                    ready=e.now+override['preparation_seconds']
                    self.inwood_turns.append(dict(vehicle=vehicle,incoming=duties[number-1]['trip_id'],
                        outgoing=tid,arrival_s=e.now,scheduled_departure_s=first,**turn_reason))
                    turn_reason=None
                elif parking['mode']=='via_storage' and not (
                    e.now>=parking.get('park_end_s',float('inf'))-60.0
                    and (assignment['movement_id'] in self.departures or assignment['movement_id'] in self.library.index)
                ):
                    ready=yield from self.move(vehicle,parking['entry_id'])
                    key=parking['exit_id']
                    ready=yield from self.move(vehicle,key,initial_put_in_start(ready,first,self.library.index[key]['planning_seconds'],self.op['minimum_station_stop'],parking.get('exit_dispatch_advance_s',0.)),inwood_yard_exit=inwood_departure)
                elif assignment['movement_id'] in self.departures:
                    if self.prepared_movements.pop(vehicle,None):
                        e.coordinator.end(vehicle)
                    override=self.departures[assignment['movement_id']]
                    ready=e.now+override['preparation_seconds']
                else:
                    if self.prepared_movements.get(vehicle)!=assignment['movement_id'] and self.prepared_movements.pop(vehicle,None):
                        e.coordinator.end(vehicle)
                    ready=yield from self.move(vehicle,assignment['movement_id'])
            legs=self.service_legs[trip['pattern_id']]
            approach = (trip['service'], rows[-2]['platform'], rows[-1]['platform'])
            next_key=None;is_storage=False
            if number+1==len(duties):next_key=self.final[vehicle]['entry_id'];is_storage=True
            else:
                following=duties[number+1];parking=self.between[following['trip_id']]
                skip_layup=(parking['mode']=='via_storage' and e.now>=parking.get('park_end_s',float('inf'))-60.0
                            and (following['movement_id'] in self.departures or following['movement_id'] in self.library.index))
                if parking['mode']=='via_storage' and not skip_layup:next_key=parking['entry_id'];is_storage=True
                elif following['movement_id'] not in self.departures:next_key=following['movement_id']
            prepare_at = self.terminal_prepare_at(vehicle, trip, legs, next_key, is_storage=is_storage)
            for i,phase in enumerate(legs):
                if i==0 and override is not None:phase=override['first_leg']['phases'][0]
                if approach==('A','A03N','A02N') and number+1<len(duties) and prepare_at is not None and i>=prepare_at and not turn_reason:
                    # Reconsider at each stopped position. No physical track
                    # is released when a future yard reservation is cancelled.
                    earliest=ready
                    for j in range(i,len(legs)):
                        earliest=max(earliest,rows[j]['departure_s'])+legs[j]['motion_seconds']
                        if j<len(legs)-1:earliest+=self.op['minimum_station_stop']
                    turn_reason=self.inwood_turn(trip,duties[number+1],earliest)
                    if turn_reason and self.prepared_movements.pop(vehicle,None):
                        e.coordinator.end(vehicle)
                if prepare_at is not None and i==prepare_at and next_key and not turn_reason:
                    if is_storage and number+1<len(duties):
                        following=duties[number+1];npark=self.between[following['trip_id']]
                        if (npark['mode']=='via_storage' and e.now>=npark.get('park_end_s',float('inf'))-60.0
                                and (following['movement_id'] in self.departures or following['movement_id'] in self.library.index)):
                            next_key=None if following['movement_id'] in self.departures else following['movement_id']
                            is_storage=False
                if prepare_at is not None and i==prepare_at and next_key and not turn_reason:
                    # Check the terminal arrival together with its next empty
                    # exit, before another arrival can occupy the reversal path.
                    e.coordinator.begin(vehicle,[phase,*legs[i+1:],*self.library.get(next_key)['phases']])
                    self.prepared_movements[vehicle]=(next_key,len(legs)-i)
                if vehicle in self.prepared_movements:
                    e.coordinator.phase(vehicle,i-prepare_at)
                departure=max(ready,rows[i]['departure_s'])
                bridge=self.passenger_bridge
                if bridge:bridge.stop(tid,rows[i]['platform'],e.now,departure)
                alternatives=[[phase]]
                if i==len(legs)-1 and number+1<len(duties) and vehicle not in self.prepared_movements:
                    following=duties[number+1];next_park=self.between[following['trip_id']]
                    direct_turn=(next_park['mode']=='direct' and following['movement_id'] in self.departures) or bool(turn_reason)
                    alt=self.arrival_variants.get((trip['pattern_id'],following['movement_id'])) if direct_turn else None
                    if alt is not None:
                        alternatives.append([alt['final_leg']['phases'][0]])
                task=Task(f'service:{tid}:{i}',alternatives,departure,
                    rows[i+1]['arrival_s']-(self.op['minimum_station_stop'] if i<len(legs)-1 else 0))
                corridor=self.reversible_corridor_entry(legs,i,phase)
                if corridor is not None:
                    e.coordinator.corridor_entries[task.label]=corridor
                if i==len(legs)-1:
                    e.coordinator.terminal_arrival_tasks.add(task.label)
                if approach == ('A', 'A03N', 'A02N') and i == len(legs)-2:
                    e.coordinator.dyckman_approaches[vehicle] = task.label
                result=yield task
                e.coordinator.corridor_entries.pop(task.label,None)
                e.coordinator.terminal_arrival_tasks.discard(task.label)
                if len(alternatives)>1 and result.get('choice',0)==1:
                    on_departure_berth=True
                    self.second_berth_arrivals+=1
                e.coordinator.dyckman_approaches.pop(vehicle, None)
                e.coordinator.dyckman_waited.discard(vehicle)
                if i==0:self.records[tid]['departure_s']=result['motion_start_s']
                self.stops.append(dict(instance_id=tid,stop_id=rows[i+1]['platform'],arrival_s=e.now,
                    leg_departure_s=result['motion_start_s'],scheduled_departure_s=rows[i]['departure_s']))
                if bridge:bridge.arrive(tid,rows[i+1]['platform'],e.now)
                ready=e.now+self.op['minimum_station_stop']
            self.records[tid]['arrival_s']=e.now
            if approach==('A','A03N','A02N') and number+1<len(duties) and not turn_reason:
                turn_reason=self.inwood_turn(trip,duties[number+1],e.now)
                if turn_reason and self.prepared_movements.pop(vehicle,None):
                    e.coordinator.end(vehicle)
        if duties:yield from self.move(vehicle,self.final[vehicle]['entry_id'])

    def passenger_schedule(self):
        """Unified controlled duties, stop schedules, and services across all 518 vehicles."""
        duties={}
        trips={}
        services={}
        # 25 frozen L vehicles
        for v,rows in self.base.duties.items():
            for d in rows:
                tid=d['instance_id']
                duties[tid]=dict(d,vehicle_id=v)
                trips[tid]=self.base.times[d['source_trip_id']]
                services[tid]='L'
        # 493 expanded connecting-service vehicles (background traffic excluded)
        for v,rows in self.duties.items():
            for a in rows:
                tid=a['trip_id']
                trip=self.trips[tid]
                duties[tid]=dict(instance_id=tid,vehicle_id=v,service_epoch_utc_s=0.)
                trips[tid]=[dict(stop_id=s['platform'],arrival_s=s['arrival_s'],departure_s=s['departure_s']) for s in trip['stops']]
                services[tid]=trip['service']
        return duties,trips,services

    def initialize(self):
        self.base.passenger_bridge=self.passenger_bridge;self.base.initialize()
        for vehicle,row in sorted(self.initial.items()):
            slot=self.slots[row['slot_id']];self.engine.add(vehicle,self.program(vehicle),slot['part_id'],slot['centre_m'])

    def save_results(self,out):
        out=Path(out);out.mkdir(parents=True,exist_ok=False)
        (out/'train_state.json').write_text(json.dumps(snapshot(self),indent=2))
        (out/'inwood_platform_turns.json').write_text(json.dumps(self.inwood_turns,indent=2))
        (out/'rolling_wait_trace.json').write_text(json.dumps(self.wait_trace.rows,indent=2))
        (out/'expanded_dispatch_waits.json').write_text(json.dumps(list(self.engine.coordinator.deferrals.values()),indent=2))
        for move in self.engine.moves:
            if move['label'].startswith('service:') and move['label'].endswith(':0'):
                tid=move['label'][8:-2]
                if tid in self.records:self.records[tid]['departure_s']=move['motion_start_s']
        observed=[r for r in self.records.values() if r['requested_departure_s']<=self.engine.now]
        completed=[r for r in observed if r['arrival_s'] is not None]
        due=[r for r in observed if r['requested_arrival_s']<=self.engine.now]
        for name,rows in [('trips',observed),('stops',self.stops),('movements',self.engine.moves),('protection_waits',self.engine.waits)]:
            if rows:pq.write_table(pa.Table.from_pylist(rows),out/(name+'.parquet'),compression='zstd')
        controlled_fleet=len(self.base.initial)+len(self.initial)
        bg_report=self.boundary_manager.report() if self.boundary_manager is not None else None
        if self.boundary_manager is not None:
            due_bg=[r for r in self.boundary_manager.records.values() if r['scheduled_entry_s']<=self.engine.now+1e-8]
            (out/'background_trips.json').write_text(json.dumps(due_bg,indent=2))
        pax_report=None
        if self.passenger_bridge is not None and hasattr(self.passenger_bridge,'detailed_summary'):
            self.passenger_bridge.audit_counts()
            pax_report=self.passenger_bridge.detailed_summary()
        bg_included=self.boundary_manager is not None
        pax_included=self.passenger_bridge is not None
        report=dict(diagnostic=self.diagnostic_seconds is not None,clock_s=self.engine.now,
            physical_vehicles=controlled_fleet,requested_by_cutoff=len(observed),completed=len(completed),
            scheduled_to_finish_by_cutoff=len(due),overdue_unfinished=sum(r['arrival_s'] is None for r in due),
            maximum_arrival_delay_s=max((r['arrival_s']-r['requested_arrival_s'] for r in completed),default=None),
            occupancy=self.engine.audit(),body_coverage=self.engine.check_body_coverage(),
            rolling=self.engine.rolling.report(),speed_errors=self.engine.rolling.speed_errors,
            pending=len(self.engine.pending),moving=len(self.engine.rolling.states),finished_programs=len(self.engine.completed),
            second_berth_arrivals=self.second_berth_arrivals,
            simulation_setup_complete=bool(self.diagnostic_seconds is None and bg_included and pax_included),
            background_services_included=bg_included,passengers_included=pax_included)
        if bg_report is not None:
            report['background']=bg_report
        if pax_report is not None:
            report['passengers']=pax_report
        (out/'report.json').write_text(json.dumps(report,indent=2));(out/'blocked_details.json').write_text(json.dumps(self.engine.blocked_details,indent=2))
        return report


def main(args):
    pax_factory=None
    if args.passengers is not None:
        from expanded_passengers import expanded_passenger_factory
        pax_factory=expanded_passenger_factory(args.passengers)
    env=RailEnvironment(
        simulator_factory=lambda:ExpandedBaseline(args.fleet,args.paths,args.timings,args.departures,args.storage,args.diagnostic_seconds,arrivals=args.arrivals,background=args.background),
        passenger_factory=pax_factory,
    )
    controller=FollowTimetable();batch=env.reset();last=time.monotonic()
    while not env.done:
        try:batch=env.step(controller.act(batch)).decisions
        except Exception as error:
            env.sim.save_results(args.output_dir)
            (args.output_dir/'failure.json').write_text(json.dumps(dict(error=repr(error),clock_s=env.sim.engine.now),indent=2))
            raise
        env.sim.wait_trace.sample(env.sim)
        if time.monotonic()-last>30:
            print(json.dumps(dict(clock_s=env.sim.engine.now,steps=env.sequence,completed=sum(r['arrival_s'] is not None for r in env.sim.records.values()))),flush=True);last=time.monotonic()
    result=env.export(args.output_dir);print(json.dumps(result,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for arg in ('fleet','paths','timings','departures','storage','output-dir'):p.add_argument('--'+arg,required=True,type=Path)
    p.add_argument('--diagnostic-seconds',type=float)
    p.add_argument('--arrivals',type=Path)
    p.add_argument('--background',type=Path)
    p.add_argument('--passengers',type=Path)
    main(p.parse_args())
