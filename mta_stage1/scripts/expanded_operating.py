"""User-approved connecting-service research settings, separate from frozen L."""
import json
from pathlib import Path
from data_core import SERVICES,validate_parameter

CONFIG=Path(__file__).resolve().parents[1]/'configs/expanded_operating_assumptions.json'


def approved_config():
    """Materialize the exact December 3 approved proposal; no fitted values."""
    def parameter(name,value,unit,low=None,high=None,source=None):
        return dict(name=name,value=value,unit=unit,low=value if low is None else low,
            high=value if high is None else high,status='synthetic_assumption',
            source=source or 'User-approved December 3 expanded operating assumptions; research approximation')
    classes={};services={}
    for key,routes,cars,length,capacity in [
        ('A_10',['1','2','3','4','5','6'],10,155.448,1100),
        ('B_10',['A','E','F','N','Q','R','W'],10,182.88,1450),
        ('B_8',['C','J','M','Z'],8,146.304,1160),('B_5',['G'],5,91.44,725)]:
        classes[key]=dict(parameters=[parameter('length',length,'m'),parameter('car_count',cars,'cars'),
            parameter('capacity',capacity,'people',int(capacity*.8),int(capacity*1.2),
                'NYC CEQR 2025 Table 16-8 per-car scheduling load guideline, adopted as assumed boarding cap'),
            parameter('boarding_rate',1.5*cars,'people/s',cars,2.5*cars),
            parameter('alighting_rate',2*cars,'people/s',1.25*cars,3*cars),
            parameter('acceleration',1.,'m/s2',.8,1.2),parameter('braking',1.1,'m/s2',.8,1.3)])
        services.update({s:key for s in routes})
    return dict(approved_by_user='2026-12-03',proposal='docs/2026-12-03-expanded-operating-assumptions-proposal.md',
        status='approved_research_assumptions',service_classes=services,classes=classes,
        operating=[parameter('mainline_speed_cap',20,'m/s',15,24),parameter('switch_speed_cap',10,'mph',5,15),
            parameter('protection_margin',25,'m',15,50),parameter('minimum_station_stop',10,'s',5,20),
            parameter('terminal_preparation',120,'s',60,240)],
        passenger_generation=dict(rule='poisson_od_counts_uniform_hourly_arrivals_v1',seed=20261121,
            source='October 2026 OD estimates; user-approved December 3',scope='both_endpoints_modeled',
            capacity_scales_demand=False),
        walking_zero_minimum=dict(low_s=180,base_s=270,high_s=360,approved_by_user='2026-12-03',
            status='synthetic_assumption',scope='different platforms only; preserve source zero separately'),
        end_door_allowance=parameter('end_door_allowance',2.5,'m',2.,3.),
        partial_platforms={'302':dict(open_front_cars=5,service='3',
            source='https://www.mta.info/document/130881',rate_rule='Scale approved per-car rates by five open cars')},
        frozen_l='Load the existing frozen L profile separately; no L defaults here',
        remaining='Per-platform positions/lengths and prescribed paths/storage must pass their own validation')


def load_profiles(path=CONFIG):
    config=json.loads(path.read_text())
    if config.get('status')!='approved_research_assumptions':raise ValueError('Unapproved operating settings')
    if set(config['service_classes'])!=set(SERVICES)-{'L'}:raise ValueError('Incomplete connecting-service classes')
    for profile in config['classes'].values():
        for row in profile['parameters']:
            if validate_parameter(row):raise ValueError(f'Invalid vehicle setting: {row}')
    for row in config['operating']:
        if validate_parameter(row):raise ValueError(f'Invalid operating setting: {row}')
    return config


def vehicle_settings(service,config=None):
    if service=='L':raise ValueError('Use the separate frozen L settings')
    config=config or load_profiles();key=config['service_classes'][service]
    return {p['name']:p['value'] for p in config['classes'][key]['parameters']}


if __name__=='__main__':
    with CONFIG.open('x') as f:json.dump(approved_config(),f,indent=2)
    load_profiles()
