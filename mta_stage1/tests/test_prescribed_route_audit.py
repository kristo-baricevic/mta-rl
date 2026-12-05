import copy
import sys
from pathlib import Path

import pytest
from shapely.geometry import LineString

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from expanded_connectors import ContactGraph
from prescribed_routes import PrescribedRoutes
from audit_prescribed_routes import audit_path


def fixture():
    graph=ContactGraph({'a':LineString([(0,0),(100,0)]),'b':LineString([(100,0),(200,0)])},unit_m=1)
    a=dict(part_id='a',centre_m=10,direction=1,platform_id='A',train_length_m=10)
    b=dict(part_id='b',centre_m=90,direction=1,platform_id='B',train_length_m=10)
    route=PrescribedRoutes(graph).solve([[a],[b]],[200])
    return graph,dict(pattern_id='p',resolved=True,platform_ids=['A','B'],chosen=route)


def test_independent_audit_rejects_altered_geometry_distance_and_stops():
    graph,record=fixture()
    assert audit_path(record,graph)==dict(stops=2,legs=1,track_changes=1)
    for field,value in [('from_m',5),('length_m',99)]:
        damaged=copy.deepcopy(record);damaged['chosen']['legs'][0]['segments'][1][field]=value
        with pytest.raises(ValueError):audit_path(damaged,graph)
    damaged=copy.deepcopy(record);damaged['platform_ids']=['B','A']
    with pytest.raises(ValueError,match='stop sequence'):audit_path(damaged,graph)
    damaged=copy.deepcopy(record);damaged['chosen']['points'][0]['train_length_m']=30
    with pytest.raises(ValueError,match='does not fit'):audit_path(damaged,graph)


def test_independent_audit_rejects_an_unplanned_reversal():
    graph,record=fixture()
    record['chosen']['points'][1]['direction']=-1
    with pytest.raises(ValueError,match='arrival direction'):audit_path(record,graph)


def test_independent_audit_checks_operating_direction_on_each_track():
    graph,record=fixture()
    with pytest.raises(ValueError,match='operating direction'):
        audit_path(record,graph,direction_rules={'b':{-1}})
