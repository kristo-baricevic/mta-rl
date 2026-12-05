import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def test_shared_geometry_has_one_resource_and_no_passenger_track_connection():
    from expanded_paths import compile_evidence
    patterns=[dict(pattern_id=s,service=s,stop_ids=['aS','bS']) for s in ['F','G']]
    candidates=[dict(station_id=s,part_id='IND-E-1::part0',physical_route_id='IND-E-1',
        offset_along_geometry_m=x) for s,x in [('a',100),('b',200)]]
    usage=[dict(service=s,station_id=p,direction='S',source_track='E1',trip_type='0',revenue_service='1',location_kind='passenger_station') for s in ['F','G'] for p in ['a','b']]
    result=compile_evidence(patterns,usage,candidates)
    assert len(result['resources'])==1
    assert len(result['sections'])==1
    assert result['sections'][0]['services']==['F','G']
    assert result['sections'][0]['length_m']==100
    assert not result['simulation_ready']  # Geometry alone is not operating permission.


def test_different_parts_and_missing_points_never_get_joined():
    from expanded_paths import compile_evidence
    patterns=[dict(pattern_id='g',service='G',stop_ids=['aS','bS'])]
    candidates=[dict(station_id=s,part_id=f'IND-E-1::part{i}',physical_route_id='IND-E-1',offset_along_geometry_m=100) for i,s in enumerate(['a','b'])]
    usage=[dict(service='G',station_id=s,direction='S',source_track='E1',trip_type='0',revenue_service='1',location_kind='passenger_station') for s in ['a','b']]
    result=compile_evidence(patterns,usage,candidates)
    assert not result['sections']
    assert result['paths'][0]['issues'][0]['reason']=='connector_path_requires_review'


def test_unmatched_alternate_track_cannot_be_silently_ignored():
    from expanded_paths import compile_evidence
    candidates=[dict(station_id='a',part_id='IND-E-1::part0',physical_route_id='IND-E-1',offset_along_geometry_m=100)]
    usage=[dict(service='G',station_id='a',direction='S',source_track=t,trip_type='0',revenue_service='1',location_kind='passenger_station') for t in ['E1','D1']]
    result=compile_evidence([dict(pattern_id='g',service='G',stop_ids=['aS','bS'])],usage,candidates)
    assert result['paths'][0]['issues'][0]['reason']=='platform_track_requires_review'


def test_exact_stopping_pattern_does_not_borrow_a_short_turns_track():
    from expanded_paths import compile_evidence
    patterns=[dict(pattern_id='through',service='G',stop_ids=['aS','bS'])]
    candidates=[dict(station_id=s,part_id='IND-E-1::part0',physical_route_id='IND-E-1',offset_along_geometry_m=x) for s,x in [('a',100),('b',200)]]
    trips=[dict(id='normal',service='G',trip_type='0',passenger_stops=['a','b'],locations=['a','b'],tracks=['E1','E1']),
        dict(id='short',service='G',trip_type='0',passenger_stops=['a'],locations=['a'],tracks=['EM'])]
    got=compile_evidence(patterns,[],candidates,trip_evidence=trips)
    assert got['paths'][0]['continuous_geometry']
    assert got['paths'][0]['matched_working_trips']==['normal']


def test_missing_stopping_pattern_stays_unresolved():
    from expanded_paths import compile_evidence
    p=[dict(pattern_id='missing',service='G',stop_ids=['aS','bS'])]
    got=compile_evidence(p,[],[],trip_evidence=[])
    assert not got['paths'][0]['continuous_geometry']
    assert got['paths'][0]['matched_working_trips']==[]


def test_endpoint_connections_require_physical_contact_not_crossing():
    from expanded_paths import endpoint_connection
    from shapely.geometry import LineString
    assert endpoint_connection(LineString([(0,0),(100,0)]),LineString([(100,-100),(100,100)]))==(100,100)
    assert endpoint_connection(LineString([(0,0),(100,0)]),LineString([(50,-100),(50,100)])) is None
    assert endpoint_connection(LineString([(0,0),(100,0)]),LineString([(100,0,20),(100,100,20)])) is None


def test_reviewed_alias_is_station_and_service_specific():
    from expanded_paths import compile_evidence
    c=[dict(station_id='a',part_id='IND-E-1::part0',physical_route_id='IND-E-1',offset_along_geometry_m=1)]
    u=[dict(service=s,station_id='a',direction='S',source_track='D1',trip_type='0',revenue_service='1',location_kind='passenger_station') for s in ['G','F']]
    p=[dict(pattern_id=s,service=s,stop_ids=['aS','bS']) for s in ['G','F']]
    aliases=[dict(service='G',station_id='a',source_track='D1',physical_route_id='IND-E-1',evidence='explicit reviewed fixture')]
    got=compile_evidence(p,u,c,aliases=aliases)
    assert next(r for r in got['platforms'] if r['service']=='G' and r['platform_id']=='aS')['part_id']=='IND-E-1::part0'
    assert next(r for r in got['platforms'] if r['service']=='F' and r['platform_id']=='aS')['part_id'] is None
def test_historical_variants_preserve_whole_track_sequences_without_hybrids():
    from expanded_paths import compile_variants
    patterns=[dict(pattern_id='g',service='G',stop_ids=['aS','bS'])]
    candidates=[dict(station_id=s,part_id=f'IND-E-{track}::part0',physical_route_id=f'IND-E-{track}',
                     offset_along_geometry_m=x) for s,x in [('a',100),('b',200)] for track in (1,2)]
    trips=[dict(id=id,service='G',trip_type='0',passenger_stops=['a','b'],locations=['a','b'],tracks=tracks)
           for id,tracks in [('first',['E1','E1']),('second',['E2','E2']),('repeat',['E1','E1'])]]
    got=compile_variants(patterns,[],candidates,trip_evidence=trips)
    assert len(got['paths'])==2
    assert {tuple(p['part_id'] for p in r['platform_locations']) for r in got['paths']}=={
        ('IND-E-1::part0','IND-E-1::part0'),('IND-E-2::part0','IND-E-2::part0')}
    assert sorted(len(r['matched_working_trips']) for r in got['paths'])==[1,2]
    assert len({r['variant_id'] for r in got['paths']})==2
    assert not got['simulation_ready']


def test_station_chain_crosswalk_resolves_numbered_track_at_adjacent_lines():
    from expanded_paths import compile_evidence
    patterns=[dict(pattern_id='one',service='1',stop_ids=['127S'])]
    usage=[dict(service='1',station_id='127',direction='S',source_track='01',trip_type='0',
                revenue_service='1',location_kind='passenger_station')]
    candidates=[dict(station_id='127',part_id=f'IRT-{chain}-1::part0',physical_route_id=f'IRT-{chain}-1',
                     offset_along_geometry_m=100) for chain in ('C','CC','V')]
    got=compile_evidence(patterns,usage,candidates,station_chains={'127':['IRT-V']})
    assert got['platforms'][0]['part_id']=='IRT-V-1::part0'
    ambiguous=compile_evidence(patterns,usage,candidates,station_chains={'127':['IRT-C','IRT-V']})
    assert ambiguous['platforms'][0]['part_id'] is None

