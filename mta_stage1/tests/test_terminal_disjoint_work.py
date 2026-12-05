import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from physical_core import Engine,Protection,Task
from terminal_coordination import TerminalCoordinator


@pytest.mark.parametrize('shared_switch',[False,True])
def test_only_conflicting_routes_need_a_clearance_time(shared_switch,monkeypatch):
    groups={'shared':dict(parts=[],mainline_intervals_m={'a':[500,510],'b':[500,510]})} if shared_switch else {}
    e=Engine(Protection({'a':1000,'b':1000},groups,length=100),0)
    e.coordinator=TerminalCoordinator(e,protect_service=True)
    def program(part,label):
        yield Task(label,[[dict(segments=[dict(part_id=part,from_m=100,to_m=900,length_m=800,speed_cap_m_s=10)])]],0)
    e.add('arrival',program('a','park_canarsie'),'a',100)
    e.add('departure',program('b','service:test:0'),'b',100)
    calls=[];original=e.motion_for
    def counted(*args):
        calls.append(args)
        return original(*args)
    monkeypatch.setattr(e,'motion_for',counted)
    task=e.pending['arrival'][0]
    allowed=e.coordinator.permits('arrival',task,e.pending_routes['arrival'][0])
    assert allowed is (not shared_switch)
    assert bool(calls) is shared_switch
