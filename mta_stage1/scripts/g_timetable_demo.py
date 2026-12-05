"""GTFS G-service corridor for the bounded L–G transfer demonstration.

Two directional tracks follow projected GTFS distances. Upstream/downstream
extensions are abstract staging buffers, not claims about actual terminal tracks.
"""
from pathlib import Path
from collections import defaultdict
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import hashlib
import pyarrow.parquet as pq
from pyproj import Transformer
from shapely.geometry import LineString,Point
from physical_core import Task,Motion
from data_core import active_services,service_epoch,trip_key

ROOT=Path(__file__).resolve().parents[1]


def load_g_inputs(start,end):
    if end<=start:raise ValueError('Empty service window')
    read=lambda n:pq.read_table(ROOT/'data'/f'{n}.parquet').to_pylist()
    templates={r['trip_id']:r for r in read('trip_templates') if r['service']=='G'}
    calendar=read('calendar');exceptions=read('calendar_dates');instances=[]
    # GTFS times can exceed 24:00. The prebuilt 28-day table starts on Monday
    # and omits Sunday's after-midnight service, so enumerate the source calendar.
    lookback=int(max(t['last_arrival_s'] for t in templates.values())//86400)+2
    day=datetime.fromtimestamp(start,ZoneInfo('America/New_York')).date()-timedelta(days=lookback)
    last_day=datetime.fromtimestamp(end,ZoneInfo('America/New_York')).date()+timedelta(days=1)
    while day<=last_day:
        epoch=service_epoch(day);active=active_services(day,calendar,exceptions)
        for t in templates.values():
            if t['service_id'] in active and epoch+t['first_departure_s']<end and epoch+t['last_arrival_s']>=start:
                instances.append(dict(instance_id=trip_key(day,t['trip_id']),service_date=day.isoformat(),
                    source_trip_id=t['trip_id'],service_epoch_utc_s=epoch,departure_utc_s=epoch+t['first_departure_s']))
        day+=timedelta(days=1)
    instances.sort(key=lambda r:(r['departure_utc_s'],r['instance_id']))
    if not instances:raise ValueError('No G service in requested calendar window')
    wanted={r['source_trip_id'] for r in instances};times=defaultdict(list);shapes=defaultdict(list)
    for r in read('stop_times'):
        if r['trip_id'] in wanted:times[r['trip_id']].append(r)
    for rows in times.values():rows.sort(key=lambda r:r['stop_sequence'])
    for r in read('service_shapes'):
        if r['shape_id'].startswith('G.'):shapes[r['shape_id']].append(r)
    stops={r['stop_id']:r for r in read('stops')};project=Transformer.from_crs(4326,32618,always_xy=True).transform
    corridors={};trips=[]
    for index,instance in enumerate(instances):
        template=templates[instance['source_trip_id']];direction='N' if template['direction_id']=='0' else 'S'
        rows=times[instance['source_trip_id']];stop_ids=[r['stop_id'] for r in rows]
        if direction not in corridors:
            shape=LineString([project(float(r['shape_pt_lon']),float(r['shape_pt_lat']))
                for r in sorted(shapes[template['shape_id']],key=lambda r:int(r['shape_pt_sequence']))])
            positions=[shape.project(Point(project(float(stops[k]['stop_lon']),float(stops[k]['stop_lat'])))) for k in stop_ids]
            if any(b<=a for a,b in zip(positions,positions[1:])):raise ValueError('Nonmonotonic G shape projection')
            corridors[direction]=dict(shape_id=template['shape_id'],stop_ids=stop_ids,positions=positions,
                coordinates=list(shape.coords))
        corridor=corridors[direction]
        if stop_ids!=corridor['stop_ids']:raise ValueError('Unsupported G stopping pattern in this demonstration')
        trips.append(dict(instance_id=instance['instance_id'],source_trip_id=instance['source_trip_id'],
            service_date=instance['service_date'],service_epoch_utc_s=instance['service_epoch_utc_s'],
            vehicle_id=f'Gdemo{index:03d}',direction=direction,track=f'DEMO-G-{direction}',
            stops=[dict(stop_id=r['stop_id'],arrival_s=instance['service_epoch_utc_s']+r['arrival_s'],
                departure_s=instance['service_epoch_utc_s']+r['departure_s'],position_m=x,
                name=stops[r['stop_id']]['stop_name']) for r,x in zip(rows,corridor['positions'])]))
    transfer=next(r for r in read('direct_l_transfers') if r['from_station']=='L10' and r['to_station']=='G29')
    names=['calendar','calendar_dates','trip_templates','stop_times','stops','service_shapes','direct_l_transfers']
    return dict(start_s=start,end_s=end,trips=trips,corridors=corridors,
        walking_seconds=[transfer['walking_low_s'],transfer['walking_base_s'],transfer['walking_high_s']],
        transfer_train_movement_allowed=transfer['train_movement_allowed'],transfer_source=transfer,
        source_sha256={n:hashlib.sha256((ROOT/'data'/f'{n}.parquet').read_bytes()).hexdigest() for n in names},
        assumptions=dict(speed_cap_m_s=20,minimum_station_stop_s=10,protection_envelope_m=150,
            fleet='one initially present vehicle per selected G trip; no G terminal reuse',
            track='two independent directional corridors; GTFS shape distances, not reviewed track geometry',
            terminals='abstract upstream/downstream staging extensions; no switches or crossovers',
            shared_services='F service and other shared-track operations are not included'))


class GService:
    def __init__(self,engine,inputs,departure_delays=None):
        self.engine=engine;self.inputs=inputs;self.delays=departure_delays or {};self.bridge=None
        self.records={};self.stops=[];self.initial_positions={};self.storage_positions={};self.positions={}
        for direction,corridor in inputs['corridors'].items():
            trips=[t for t in inputs['trips'] if t['direction']==direction];count=len(trips)
            offset=200*(count+1);track=f'DEMO-G-{direction}';last=corridor['positions'][-1]+offset
            engine.p.lengths[track]=last+200*(count+1)
            engine.rolling.parts.add(track)
            for i,t in enumerate(trips):
                v=t['vehicle_id'];self.initial_positions[v]=(track,offset-200*(i+1))
                self.storage_positions[v]=(track,last+200*(count-i))
                self.positions[t['instance_id']]=[offset+s['position_m'] for s in t['stops']]

    @staticmethod
    def segment(track,a,b):
        return dict(part_id=track,from_m=a,to_m=b,length_m=abs(b-a),speed_cap_m_s=20.)

    def program(self,t):
        e=self.engine;v=t['vehicle_id'];trip=t['instance_id'];rows=t['stops'];points=self.positions[trip];track=t['track']
        first=rows[0]['departure_s'];last=rows[-1]['arrival_s']
        self.records[trip]=dict(instance_id=trip,vehicle_id=v,requested_departure_s=first,
            requested_arrival_s=last,departure_s=None,arrival_s=None,origin=rows[0]['stop_id'],destination=rows[-1]['stop_id'])
        entry=self.segment(track,self.initial_positions[v][1],points[0])
        yield Task('g_demo_putin',[[dict(segments=[entry])]],max(e.now,first-Motion([entry]).duration-10),first-10)
        ready=e.now+10
        for i,(a,b) in enumerate(zip(points,points[1:])):
            departure=max(ready,rows[i]['departure_s']+self.delays.get((trip,rows[i]['stop_id']),0))
            if self.bridge:self.bridge.stop(trip,rows[i]['stop_id'],e.now,departure)
            result=yield Task(f'service:{trip}:{i}',[[dict(segments=[self.segment(track,a,b)])]],
                departure,rows[i+1]['arrival_s']-(10 if i<len(points)-2 else 0))
            if i==0:self.records[trip]['departure_s']=result['motion_start_s']
            self.stops.append(dict(instance_id=trip,stop_id=rows[i+1]['stop_id'],arrival_s=e.now,
                leg_departure_s=result['motion_start_s'],scheduled_departure_s=rows[i]['departure_s']))
            if self.bridge:self.bridge.arrive(trip,rows[i+1]['stop_id'],e.now)
            ready=e.now+10
        self.records[trip]['arrival_s']=e.now
        yield Task('g_demo_store',[[dict(segments=[self.segment(track,points[-1],self.storage_positions[v][1])])]],ready)

    def initialize(self):
        for t in self.inputs['trips']:
            v=t['vehicle_id'];self.engine.add(v,self.program(t),*self.initial_positions[v])
