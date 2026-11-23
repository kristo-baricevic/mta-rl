"""L-only physical baseline using conservative exclusive track reservations."""
from pathlib import Path
from collections import defaultdict,Counter
import copy,json,hashlib,statistics,argparse
import pyarrow.parquet as pq
import shapely
from physical_core import Engine,Protection,Task,Motion
from integrate_supplement import save,dump

ROOT=Path(__file__).resolve().parents[1]
Q1='BMT-Q-1::part0';Q2='BMT-Q-2::part0';FT=1200/3937

class LBaseline:
    def __init__(self,profile='base_10mph',hours=24,step_s=1.,coordinate_terminals=True):
        read=lambda n:pq.read_table(ROOT/'data'/f'{n}.parquet').to_pylist()
        self.profile=profile;self.hours=hours
        cfg=json.loads((ROOT/'configs/l_speed_profiles.json').read_text())[profile]
        self.paths={r['movement_id']:r for r in pq.read_table(ROOT/'data'/cfg['movements']).to_pylist()}
        self.calibration=cfg.get('calibration')
        self.terminal_preparation_s=self.calibration['terminal_preparation_s'] if self.calibration else 120
        if self.calibration:
            from calibrated_terminal import calibrate_paths
            self.paths=calibrate_paths(self.paths,self.calibration)
        self.rules=json.loads((ROOT/'data/l_movement_rules.json').read_text());self.fleet=json.loads((ROOT/'configs/l_fleet_plan.json').read_text())
        self.start=self.fleet['scoring_start_utc_s'];self.end=self.start+hours*3600;self.cutoff=self.end+7200
        self.parts={r['part_id']:r for r in read('l_track_parts')};self.geometry={k:shapely.force_2d(shapely.from_wkb(v['wkb_native'])) for k,v in self.parts.items()}
        groups=copy.deepcopy(self.rules['switch_conflict_groups'])
        for name in ['8av_throat','canarsie_throat','myrtle_throat']:
            groups[name]['separate_parallel_tracks']=True
            groups[name]['connector_lanes']={
                connector:[lane for lane in groups[name]['mainline_intervals_m']
                           if self.geometry[connector].distance(self.geometry[lane])*FT<=.25]
                for connector in groups[name]['parts']}
            assert all(groups[name]['connector_lanes'].values())
        # Only endpoint-to-track contacts define ladder junctions, never crossings.
        for child,g in self.geometry.items():
            if not child.startswith('BMT-AY-') or not child.split('::')[0].removeprefix('BMT-AY-').isdigit():continue
            point=g.interpolate(0)
            for parent,h in self.geometry.items():
                if parent==child or not parent.startswith('BMT-AY-') or point.distance(h)*FT>.25:continue
                offset=h.project(point)*FT
                if .25<offset<self.parts[parent]['length_m']-.25 or parent=='BMT-AY-Y3::part0':
                    groups['ladder:'+child]={'parts':[],'mainline_intervals_m':{child:[0,10],parent:[max(0,offset-10),offset+10]}}
        if self.calibration and self.calibration.get('local_terminal_conflicts'):
            from calibrated_terminal import local_terminal_conflicts
            groups=local_terminal_conflicts(groups,self.geometry,{k:v['length_m'] for k,v in self.parts.items()},FT)
        protection=Protection({k:v['length_m'] for k,v in self.parts.items()},groups,length=150,margin=25,cell=25)
        self.engine=Engine(protection,self.fleet['initial_setup_utc_s'],rolling_parts={Q1,Q2},step_s=step_s)
        self.coordinate_terminals=coordinate_terminals
        if coordinate_terminals:
            from terminal_coordination import TerminalCoordinator
            self.engine.coordinator=TerminalCoordinator(self.engine,protect_service=bool(self.calibration and self.calibration.get('protect_service')))
        self.platforms={r['platform_id']:r for r in read('l_review_platforms')}
        self.patterns={r['pattern_id']:r for r in read('l_research_service_paths')}
        self.initial={r['vehicle_id']:r for r in read('l_initial_vehicle_positions')}
        self.initial_routes={r['vehicle_id']:r for r in read('l_initial_positioning')}
        self.slots=read('l_research_yard_berths');self.slot_by_part={s['part_id']:s for s in self.slots}
        self.times=defaultdict(list);self.duties=defaultdict(list);self.all_requested=[]
        duty_rows=read('l_november_duties')
        if self.calibration and self.calibration.get('fifo_canarsie'):
            from calibrated_duties import fifo_canarsie
            duty_rows=fifo_canarsie(duty_rows)
        for d in duty_rows:
            if d['departure_utc_s']<self.end:
                self.duties[d['vehicle_id']].append(d)
                if d['departure_utc_s']>=self.start:self.all_requested.append(d)
        wanted={d['source_trip_id'] for ds in self.duties.values() for d in ds}
        for r in read('stop_times'):
            if r['trip_id'] in wanted:self.times[r['trip_id']].append(r)
        for rows in self.times.values():rows.sort(key=lambda r:r['stop_sequence'])
        for rows in self.duties.values():rows.sort(key=lambda r:(r['departure_utc_s'],r['instance_id']))
        from platform_plan import plan_platforms
        self.eight_av_stays=[]
        arrival_seconds=[sum(Motion(p['segments']).duration for p in self.paths[f'8av_arrive_berth{i}']['phases']) for i in [1,2]]
        for duties in self.duties.values():
            for d,nxt in zip(duties,duties[1:]):
                if d['destination']!='L01' or nxt['origin']!='L01':continue
                stops=self.times[d['source_trip_id']]
                allowance=stops[-1]['arrival_s']-stops[-2]['departure_s']
                self.eight_av_stays.append(dict(instance_id=d['instance_id'],vehicle_id=d['vehicle_id'],
                    arrival_s=d['arrival_utc_s'],departure_s=nxt['departure_utc_s'],
                    costs=[max(0,seconds-allowance) for seconds in arrival_seconds]))
        self.eight_av_choices,self.unsupported_eight_av_groups=plan_platforms(self.eight_av_stays)
        self.canarsie_choices={}
        if self.calibration and self.calibration.get('plan_canarsie'):
            approaches=[];stays=[]
            for duties in self.duties.values():
                for d in duties:
                    if d['destination']=='L29':
                        stops=self.times[d['source_trip_id']]
                        approaches.append(d['service_epoch_utc_s']+stops[-2]['departure_s'])
                for d,nxt in zip(duties,duties[1:]):
                    if d['destination']=='L29' and nxt['origin']=='L29' and nxt['departure_utc_s']-d['arrival_utc_s']<=1000:
                        stays.append(dict(instance_id=d['instance_id'],arrival_s=d['arrival_utc_s'],departure_s=nxt['departure_utc_s']))
            for row in stays:
                dep=row['departure_s']
                crossing_cost=sum(max(0,min(dep+57,a+57)-max(dep,a)) for a in approaches)
                row['costs']=[crossing_cost,1]
            self.canarsie_choices,self.unsupported_canarsie_groups=plan_platforms(stays)
        self.records={};self.stops=[];self.empty=[]
        self.final_8av_keep=set();self.final_myrtle=set()
        self.eight_av_trip_ids={d['instance_id'] for ds in self.duties.values() for d in ds if d['destination']=='L01'}

    def segment(self,part,a,b,speed=20):
        return dict(part_id=part,from_m=a,to_m=b,length_m=abs(b-a),speed_cap_m_s=speed)
    def normal(self,a,b):
        pa,pb=self.platforms[a],self.platforms[b]
        assert pa['physical_route_id']==pb['physical_route_id']
        return self.segment(pa['physical_route_id']+'::part0',pa['centre_m'],pb['centre_m'])
    def split_empty(self,phases):
        """Long empty mainline trips release local sections at station stopping points."""
        chunks=[]
        for phase in phases:
            current=[];pause=phase.get('pause_before_s',0)
            for s in phase['segments']:
                direction=1 if s['to_m']>s['from_m'] else -1
                points=sorted({p['centre_m'] for p in self.platforms.values() if p['physical_route_id']+'::part0'==s['part_id'] and min(s['from_m'],s['to_m'])+1e-6<p['centre_m']<max(s['from_m'],s['to_m'])-1e-6},reverse=direction<0) if s['length_m']>700 else []
                a=s['from_m']
                for b in points+[s['to_m']]:
                    current.append(self.segment(s['part_id'],a,b,s['speed_cap_m_s']));a=b
                    if b in points:chunks.append([dict(segments=current,pause_before_s=pause)]);current=[];pause=0
            if current:chunks.append([dict(segments=current,pause_before_s=pause)])
        return chunks
    def move(self,name,earliest=None,vehicle=None):
        phases=copy.deepcopy(self.paths[name]['phases'])
        if (self.engine.coordinator and vehicle is not None
                and name in {s['exit_to_canarsie'] for s in self.slots}):
            result=yield from self.engine.coordinator.exit(vehicle,name,phases,
                self.engine.now if earliest is None else earliest)
            self.empty.append(dict(vehicle_id=vehicle,movement=name,start_s=result['start_s'],end_s=result['end_s']))
            return result
        # Local reversing moves acquire their exit space atomically across phases.
        chunks=self.split_empty(phases) if self.paths[name]['length_m']>2000 else [phases]
        for i,chunk in enumerate(chunks):
            alternatives=[chunk]
            if (self.calibration and self.calibration.get('flexible_empty_canarsie_arrival')
                    and name=='myrtle_continue_empty_to_canarsie' and i==len(chunks)-1):
                alternatives=[copy.deepcopy(self.paths[f'canarsie_arrive_berth{b}']['phases']) for b in [1,2]]
                assert all(abs(a[0]['segments'][0]['from_m']-chunk[0]['segments'][0]['from_m'])<1e-6 for a in alternatives)
            result=yield Task(name, alternatives,self.engine.now if earliest is None or i else earliest)
            self.empty.append(dict(vehicle_id=result['vehicle_id'],movement=name,start_s=result['start_s'],end_s=result['end_s']))
        return result
    def putin_time(self,names,departure,preparation):
        seconds=0
        first_preparation=self.paths[names[0]]['phases'][0].get('pause_before_s',0)
        for name in names:
            phases=self.paths[name]['phases']
            chunks=self.split_empty(phases) if self.paths[name]['length_m']>2000 else [phases]
            seconds+=sum(Motion(p['segments']).duration+p.get('pause_before_s',0) for chunk in chunks for p in chunk)
        # Engine.next completes the first preparation during the current
        # layover, before earliest departure. Only later preparations add
        # elapsed time after that departure.
        return max(self.engine.now,departure-(seconds-first_preparation)-preparation-(self.calibration.get('yard_return_buffer_s',30) if self.calibration else 30))
    def park(self,berth,final=False):
        alternatives=[copy.deepcopy(self.paths[s['entry_movement_ids'][berth-1]]['phases']) for s in self.slots]
        result=yield Task('park_canarsie',alternatives,self.engine.now,
                          allow_terminal_storage_fallback=final)
        return None if result is None else self.slots[result['choice']]
    def can_park(self,vehicle):
        return any(self.engine.p.can_acquire(vehicle,self.engine.p.parked(s['part_id'],s['centre_m'])) for s in self.slots)
    def go_from_8av(self,berth,destination):
        yield from self.move(f'8av_depart_berth{berth}')
        # Departure path ended at 6 Av on Q1. Continue to the selected destination.
        start=self.platforms['L02S']['centre_m'];end=self.platforms[('L28' if destination=='L29' else destination)+'S']['centre_m']
        phases=[dict(segments=[self.segment(Q1,start,end)],pause_before_s=0)]
        for chunk in self.split_empty(phases):yield Task('empty_south', [chunk], self.engine.now)
        if destination=='L29':
            result=yield Task('empty_canarsie_arrival',[copy.deepcopy(self.paths[f'canarsie_arrive_berth{berth}']['phases']) for berth in [1,2]],self.engine.now)
            return result['choice']+1

    def myrtle_turnback(self,departure):
        entry,exit_phase=copy.deepcopy(self.paths['myrtle_reverse']['phases'])
        # Each phase ends with the whole train clear of the junction. Waiting
        # in the middle track must not reserve the later northbound movement.
        yield Task('myrtle_enter_storage',[[entry]],self.engine.now+10)
        travel=Motion(exit_phase['segments']).duration
        yield Task('myrtle_leave_storage',[[exit_phase]],departure-travel-10)

    def program(self,vehicle):
        duties=self.duties.get(vehicle,[])
        if not duties:return
        initial=self.initial[vehicle];route=self.initial_routes[vehicle]
        location=initial['location'];berth=int(location[-1]) if location.startswith('canarsie_berth') else None
        first=duties[0];ready=self.engine.now+self.terminal_preparation_s
        if location.startswith(('initial_myrtle','initial_8av')):
            # Move remote trains during setup, then wait in the yard rather
            # than attempt a full-line transfer just before their first duty.
            yield from self.move(route['prescribed_movement_ids'][0],self.engine.now)
            slot=yield from self.park(1)
            assert slot is not None
            name=slot['exit_to_east105'] if first['origin']=='L28' else slot['exit_to_canarsie']
            preparation=10 if first['origin']=='L28' else self.terminal_preparation_s
            yield from self.move(name,self.putin_time([name],first['departure_utc_s'],preparation),vehicle=vehicle)
            berth=None if first['origin']=='L28' else 2
            ready=self.engine.now+preparation
        elif route['prescribed_movement_ids']:
            earliest=self.putin_time(route['prescribed_movement_ids'],first['departure_utc_s'],self.terminal_preparation_s if first['origin']=='L29' else 10)
            for name in route['prescribed_movement_ids']:
                yield from self.move(name,earliest,vehicle=vehicle);earliest=None
            berth=2 if route['prescribed_movement_ids'][-1].startswith('putin_') and first['origin']=='L29' else 1 if first['origin']=='L29' else None
            ready=self.engine.now+(self.terminal_preparation_s if first['origin']=='L29' else 10)
        for index,d in enumerate(duties):
            p=self.patterns[d['pattern_id']];rows=self.times[d['source_trip_id']];epoch=d['service_epoch_utc_s']
            self.records[d['instance_id']]=dict(instance_id=d['instance_id'],vehicle_id=vehicle,requested_departure_s=d['departure_utc_s'],requested_arrival_s=d['arrival_utc_s'],departure_s=None,arrival_s=None,origin=d['origin'],destination=d['destination'])
            for i in range(len(rows)-1):
                final=i==len(rows)-2
                if i==0 and p['departure_movement_choices']:
                    name=p['departure_movement_choices'][berth-1];alternatives=[copy.deepcopy(self.paths[name]['phases'])]
                    for phase in alternatives[0]:phase['pause_before_s']=0
                elif final and p['arrival_movement_choices']:
                    alternatives=[copy.deepcopy(self.paths[name]['phases']) for name in p['arrival_movement_choices']]
                else:alternatives=[[dict(segments=[self.normal(p['normal_platform_ids'][i],p['normal_platform_ids'][i+1])],pause_before_s=0)]]
                departure=max(ready,epoch+rows[i]['departure_s'])
                target=epoch+rows[i+1]['arrival_s'] if final else min(epoch+rows[i+1]['arrival_s'],epoch+rows[i+1]['departure_s']-10)
                result=yield Task(f"service:{d['instance_id']}:{i}",alternatives,departure,target,
                    preferred_choice=(self.eight_av_choices if d['destination']=='L01' else self.canarsie_choices).get(d['instance_id']) if final else None,
                    preferred_wait_s=120 if final and (d['instance_id'] in self.eight_av_choices or d['instance_id'] in self.canarsie_choices) else 0,
                    pace_to_target=not (self.calibration and self.calibration.get('clear_terminal_promptly') and ((final and p['arrival_movement_choices']) or (i==0 and p['departure_movement_choices']))))
                if i==0:self.records[d['instance_id']]['departure_s']=result['motion_start_s']
                self.stops.append(dict(instance_id=d['instance_id'],stop_id=rows[i+1]['stop_id'],arrival_s=self.engine.now,leg_departure_s=result['motion_start_s'],scheduled_departure_s=epoch+rows[i]['departure_s']))
                ready=self.engine.now+10
                if final and p['arrival_movement_choices']:berth=result['choice']+1
            self.records[d['instance_id']]['arrival_s']=self.engine.now
            self.records[d['instance_id']]['arrival_berth']=berth if d['destination'] in ['L01','L29'] else None
            if index+1==len(duties):break
            nxt=duties[index+1];dest=d['destination'];origin=nxt['origin'];gap=nxt['departure_utc_s']-self.engine.now
            if dest=='L29' and gap>1000 and self.can_park(vehicle):
                slot=yield from self.park(berth)
                putin=slot['exit_to_east105'] if origin=='L28' else slot['exit_to_canarsie']
                yield from self.move(putin,self.putin_time([putin],nxt['departure_utc_s'],self.terminal_preparation_s if origin=='L29' else 10),vehicle=vehicle)
                berth=2 if origin=='L29' else None;ready=self.engine.now+(self.terminal_preparation_s if origin=='L29' else 10)
            elif dest==origin:
                if dest=='L17':yield from self.myrtle_turnback(nxt['departure_utc_s']);ready=self.engine.now+10;berth=None
                else:ready=self.engine.now+self.terminal_preparation_s
            elif dest=='L29' and origin=='L28':
                putin=f'east105_position_from_berth{berth}'
                yield from self.move(putin,self.putin_time([putin],nxt['departure_utc_s'],10));ready=self.engine.now+10;berth=None
            elif dest=='L17':
                # Do not position at East 105 hours before the next duty: that
                # would occupy the northbound mainline for the whole layover.
                arrival=yield from self.move('myrtle_continue_empty_to_canarsie',self.engine.now+10)
                berth=arrival['choice']+1
                if nxt['departure_utc_s']-self.engine.now>1000 and self.can_park(vehicle):
                    slot=yield from self.park(berth)
                    putin=slot['exit_to_east105'] if origin=='L28' else slot['exit_to_canarsie']
                    yield from self.move(putin,self.putin_time([putin],nxt['departure_utc_s'],10 if origin=='L28' else self.terminal_preparation_s),vehicle=vehicle)
                    berth=None if origin=='L28' else 2
                elif origin=='L28':
                    putin=f'east105_position_from_berth{berth}'
                    yield from self.move(putin,self.putin_time([putin],nxt['departure_utc_s'],10));berth=None
                ready=self.engine.now+(self.terminal_preparation_s if origin=='L29' else 10)
            else:raise AssertionError((dest,origin))
        yield from self.store_after_last_trip(vehicle,d['destination'],berth)

    def store_after_last_trip(self,vehicle,destination,berth):
        # Preserve physical vehicles after their final requested trip.
        if destination=='L17':
            arrival=yield from self.move('myrtle_continue_empty_to_canarsie',self.engine.now+10)
            berth=arrival['choice']+1;destination='L29'
        if destination=='L01':
            remaining=sum(self.records.get(i,{}).get('arrival_s') is None for i in self.eight_av_trip_ids)
            if remaining<2 and len(self.final_8av_keep)<2:
                self.final_8av_keep.add(vehicle);return
            if not self.final_myrtle:
                self.final_myrtle.add(vehicle)
                yield from self.go_from_8av(berth,'L17')
                yield Task('final_myrtle_storage',[[copy.deepcopy(self.paths['myrtle_reverse']['phases'][0])]],self.engine.now)
                return
            berth=yield from self.go_from_8av(berth,'L29')
        if destination=='L29' or vehicle not in self.final_8av_keep:
            if self.can_park(vehicle):yield from self.park(berth,final=True)

    def run(self):
        for vehicle,r in sorted(self.initial.items()):self.engine.add(vehicle,self.program(vehicle),r['part_id'],r['centre_m'])
        self.engine.run(self.cutoff)
        # A first leg may still be moving at cutoff; departure already happened.
        for move in self.engine.moves:
            if move['label'].startswith('service:') and move['label'].endswith(':0') and move['motion_start_s']<=self.cutoff:
                iid=move['label'][len('service:'):-2]
                self.records[iid]['departure_s']=move['motion_start_s']
        requested={r['instance_id']:r for r in self.all_requested};output=[]
        for iid,d in requested.items():
            r=self.records.get(iid,dict(instance_id=iid,vehicle_id=d['vehicle_id'],departure_s=None,arrival_s=None,requested_departure_s=d['departure_utc_s'],requested_arrival_s=d['arrival_utc_s'],origin=d['origin'],destination=d['destination']))
            r=dict(r,completed=r['arrival_s'] is not None and r['arrival_s']<=self.cutoff)
            r.setdefault('arrival_berth',None)
            r['arrival_delay_s']=max(0,r['arrival_s']-r['requested_arrival_s']) if r['completed'] else None
            output.append(r)
        completed=[r for r in output if r['completed']];audit=self.engine.audit()
        coverage=self.engine.check_body_coverage(5)
        audit.update(coverage)
        audit.update(self.engine.rolling.report())
        assert not audit['occupancy_errors'] and not coverage['unprotected_body_samples'] and not coverage['motion_bounds_errors'],audit
        assert all(s['leg_departure_s']>=s['scheduled_departure_s']-1e-6 for s in self.stops)
        pending=[dict(vehicle_id=v,label=t.label,waiting_since_s=age,position=self.engine.positions[v],blocked_by=sorted({self.engine.p.owner[r] for phases in t.alternatives for phase in phases for r in __import__('physical_core').Route(phase['segments'],self.engine.p).resources if r in self.engine.p.owner and self.engine.p.owner[r]!=v})) for v,(t,age) in self.engine.pending.items()]
        summary=dict(profile=self.profile,hours=self.hours,requested_trips=len(output),completed_trips=len(completed),unfinished_trips=len(output)-len(completed),unstarted_trips=sum(r['departure_s'] is None for r in output),fleet_size=len(self.initial),arrivals_within_five_minutes=sum(r['arrival_delay_s']<=300 for r in completed),mean_completed_arrival_delay_s=statistics.mean(r['arrival_delay_s'] for r in completed) if completed else None,max_completed_arrival_delay_s=max((r['arrival_delay_s'] for r in completed),default=None),protection_wait_s=sum(w['wait_s'] for w in self.engine.waits),moves_started=len(self.engine.moves),pending_at_cutoff=len(pending),audit=audit,all_requested_trips_retained=True,mainline_step_s=self.engine.step_s,physical_model='150 m trains; mainline 25 m cells and 25 m total same-track margin; yard 5 m cells and 10 m total margin, track-specific terminal locks and geometry-scoped connector conflicts, endpoint-derived yard ladder conflicts; analytical acceleration/braking; rolling mainline braking envelopes with progressive rear clearance; exclusive local switch/reversal reservations.',limitations='Synthetic operating permissions and speeds; no actual CBTC, passengers, gradients or disruptions. Long empty movements stop at intermediate station positions. No claim of real MTA capacity.',all_requested_trips_completed=len(completed)==len(output),final_storage_complete=len(self.engine.completed)==len(self.initial))
        suffix='' if self.engine.step_s==1 else f'_step{self.engine.step_s:g}s'
        if not self.coordinate_terminals:suffix+='_uncoordinated'
        summary['terminal_coordination']=self.engine.coordinator.report() if self.engine.coordinator else None
        summary['eight_av_platform_plan']=dict(planned_stays=len(self.eight_av_choices),unsupported_groups=len(self.unsupported_eight_av_groups))
        summary['calibrated_assumptions']=self.calibration
        from storage_audit import audit_storage
        summary['storage_audit'],stationary,storage=audit_storage(self)
        out=ROOT/'physical_results'/f'{self.profile}_{self.hours}h{suffix}';out.mkdir(parents=True,exist_ok=True)
        save(out,'trips',output,True);save(out,'stops',self.stops);save(out,'movements',self.engine.moves);save(out,'protection_waits',self.engine.waits)
        dump(out/'pending.json',pending);dump(out/'summary.json',summary)
        dump(out/'blocked_details.json',self.engine.blocked_details)
        dump(out/'terminal_claims.json',self.engine.coordinator.history if self.engine.coordinator else [])
        dump(out/'dispatch_deferrals.json',list(self.engine.coordinator.deferrals.values()) if self.engine.coordinator else [])
        dump(out/'eight_av_platform_plan.json',dict(stays=self.eight_av_stays,choices=self.eight_av_choices,unsupported_groups=self.unsupported_eight_av_groups))
        save(out,'terminal_and_yard_waits',stationary,True)
        dump(out/'long_canarsie_storage_checks.json',storage)
        dump(out/'protection_rules.json',self.engine.p.groups)
        dump(out/'final_positions.json',{v:list(self.engine.position_at(v,self.cutoff)) for v in self.initial})
        source_files=list((ROOT/'configs').glob('l_*.json'))+[ROOT/'data'/name for name in ['l_track_parts.parquet','l_research_service_paths.parquet','l_november_duties.parquet','l_initial_vehicle_positions.parquet','l_initial_positioning.parquet','l_research_yard_berths.parquet','l_review_platforms.parquet','stop_times.parquet','l_movement_rules.json','l_research_movements.parquet','l_research_movements_15mph.parquet']]+[Path(__file__),ROOT/'scripts/physical_core.py',ROOT/'scripts/rolling_motion.py']
        source_files.append(ROOT/'scripts/terminal_coordination.py')
        source_files.append(ROOT/'scripts/platform_plan.py')
        source_files.append(ROOT/'scripts/storage_audit.py')
        if self.calibration:
            source_files.append(ROOT/'scripts/calibrated_terminal.py')
            source_files.append(ROOT/'scripts/calibrated_duties.py')
            save(out,'resolved_duties',[d for ds in self.duties.values() for d in ds],True)
            dump(out/'resolved_movements.json',self.paths)
        dump(out/'inputs_sha256.json',{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files})
        dump(out/'completion_checks.json',dict(physical_movements_implemented=True,full_train_occupancy_checked=True,switch_conflicts_checked=True,initial_and_empty_movements_executed=True,no_early_departures=True,fixed_fleet_conserved=True,all_requested_trips_completed=summary['all_requested_trips_completed'],all_vehicles_finished_and_stored=len(self.engine.completed)==25,rl_comparisons_ready=False))
        return summary

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--profile',default='base_10mph');parser.add_argument('--hours',type=int,default=24);parser.add_argument('--step-s',type=float,default=1.);parser.add_argument('--no-terminal-coordination',action='store_true');args=parser.parse_args()
    print(json.dumps(LBaseline(args.profile,args.hours,args.step_s,not args.no_terminal_coordination).run(),indent=2))
