import sys,copy
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def fixture():
    from audit_assigned_routes import RouteAudit
    trips=[dict(id='a',service='L',stops=[dict(platform='o',arrival_s=0,departure_s=10),dict(platform='x',arrival_s=20,departure_s=20)]),
        dict(id='b',service='G',stops=[dict(platform='y',arrival_s=30,departure_s=30),dict(platform='d',arrival_s=40,departure_s=40)])]
    audit=RouteAudit(trips,dict(o='origin',x='transfer',y='transfer',d='destination'),
        [dict(from_platform='x',to_platform='y',walking_s=10)])
    row=dict(id='p',count=1,arrival_s=10,origin='origin',destination='destination',
        legs=[dict(service='L',origin='o',destination='x',intended_trip='a'),dict(service='G',origin='y',destination='d',intended_trip='b')],
        walking_s=[10],walking_estimate_s=[10],scheduled_arrival_s=40,unresolved_reason=None)
    return audit,row


def test_saved_routes_are_checked_against_actual_connections():
    audit,row=fixture();assert audit.check(row)
    changed=copy.deepcopy(row);changed['walking_s']=[0];changed['walking_estimate_s']=[0]
    with pytest.raises(ValueError,match='walking'):audit.check(changed)
    changed=copy.deepcopy(row);changed['arrival_s']=11
    with pytest.raises(ValueError,match='reached'):audit.check(changed)
    changed=copy.deepcopy(row);changed['scheduled_arrival_s']=39
    with pytest.raises(ValueError,match='arrival'):audit.check(changed)


def test_unresolved_passengers_remain_unresolved():
    audit,row=fixture();row.update(legs=[],walking_s=[],walking_estimate_s=[],scheduled_arrival_s=None,unresolved_reason='No journey')
    assert audit.check(row) is False
    row['scheduled_arrival_s']=40
    with pytest.raises(ValueError,match='inconsistent'):audit.check(row)
