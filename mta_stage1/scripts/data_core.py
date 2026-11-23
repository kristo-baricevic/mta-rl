"""Schedule and input validation helpers."""
from datetime import datetime
from zoneinfo import ZoneInfo
import re

SERVICES = ['L','A','C','E','F','M','G','J','Z','N','Q','R','W','1','2','3','4','5','6']
def service_name(route_id):
    return {'FX':'F','6X':'6'}.get(route_id,route_id)

def parse_time(value):
    if not re.fullmatch(r'\d+:\d{2}:\d{2}',value):
        raise ValueError(f'Invalid service time: {value}')
    h,m,s=map(int,value.split(':'))
    if not 0 <= m < 60 or not 0 <= s < 60:
        raise ValueError(f'Invalid service time: {value}')
    return h*3600+m*60+s

def active_services(day, calendar, exceptions):
    key=day.strftime('%Y%m%d'); weekday=day.strftime('%A').lower()
    active={r['service_id'] for r in calendar if r['start_date']<=key<=r['end_date'] and r[weekday]=='1'}
    for r in exceptions:
        if r['date']==key:
            if r['exception_type']=='1': active.add(r['service_id'])
            elif r['exception_type']=='2': active.discard(r['service_id'])
            else: raise ValueError('Unknown calendar exception')
    return active

def service_epoch(day):
    # Subtract elapsed seconds from local noon, NOT 12 hours of wall-clock arithmetic.
    return int(datetime(day.year,day.month,day.day,12,tzinfo=ZoneInfo('America/New_York')).timestamp())-43200

def trip_key(day, source_id):
    return f'{day.isoformat()}|{source_id}'

def survey_feet_to_m(value):
    return value * 1200/3937

def geometry_parts(geometry):
    if geometry.geom_type=='LineString': return [geometry]
    if geometry.geom_type=='MultiLineString': return list(geometry.geoms)
    raise ValueError(f'Not track lines: {geometry.geom_type}')

def movement_allowed(review_status, from_level, to_level):
    return review_status=='reviewed' and from_level is not None and to_level is not None and from_level==to_level

def validate_parameter(p):
    required=('value','unit','low','high','source')
    if p.get('status') not in ('source_verified','synthetic_assumption'): return ['unresolved parameter']
    if any(p.get(k) is None or p.get(k)=='' for k in required): return ['missing value, unit, source or sensitivity bounds']
    if not p['low']<=p['value']<=p['high']: return ['value outside sensitivity bounds']
    return []

def validate_times(rows):
    errors=[]; previous=-1; seqs=set()
    for r in sorted(rows,key=lambda x:int(x['stop_sequence'])):
        seq=int(r['stop_sequence']); a=parse_time(r['arrival_time']); d=parse_time(r['departure_time'])
        if seq in seqs: errors.append('duplicate stop_sequence')
        if a<previous or d<a: errors.append('time moves backwards')
        seqs.add(seq); previous=d
    return errors

def endpoint_contacts(parts, selected_ids, tolerance, unit_to_m=1):
    """Both contact directions; interior/interior crossings never imply a join."""
    import shapely
    from shapely.geometry import Point
    geoms=[g for _,g in parts]; tree=shapely.STRtree(geoms); result=[]
    for pid,g in parts:
        for end,coords in [('start',g.coords[0]),('end',g.coords[-1])]:
            p=Point(coords)
            for ix in sorted(tree.query(p.buffer(tolerance/unit_to_m))):
                other,og=parts[ix]
                if pid==other or not ({pid,other} & selected_ids): continue
                gap=p.distance(og)*unit_to_m
                if gap>tolerance: continue
                projection=og.project(p)
                result.append({'from_part':pid,'from_end':end,'to_part':other,'gap_m':gap,
                    'to_offset_m':projection*unit_to_m,
                    'contact':'endpoint' if min(projection,og.length-projection)*unit_to_m<=1 else 'interior',
                    'outside_l_extract':pid not in selected_ids or other not in selected_ids,
                    'within_1m':gap<=1,'within_3m':gap<=3,'within_10m':gap<=10,
                    'level_status':'unverified','review_status':'candidate_only','approved_for_train_movement':False})
    return result
