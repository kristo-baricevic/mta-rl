from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from physical_core import Engine,Protection,Task
from storage_audit import stationary_intervals

def test_wait_audit_uses_executed_movements_and_keeps_final_parking_separate():
    e=Engine(Protection({'track':1000},{},length=100),0)
    def phase(a,b):return dict(segments=[dict(part_id='track',from_m=a,to_m=b,length_m=abs(b-a),speed_cap_m_s=10)])
    def program():
        yield Task('first',[[phase(100,500)]],10)
        yield Task('second',[[phase(500,100)]],e.now+50)
    e.add('train',program(),'track',100);e.run(200)
    waits=stationary_intervals(e,0,200)
    assert len(waits)==3
    assert waits[0]['start_s']==0 and waits[0]['end_s']==10
    assert waits[1]['end_s']-waits[1]['start_s']==50
    assert waits[1]['position']==('track',500)
    assert waits[-1]['start_s']==e.moves[-1]['end_s']
    assert waits[-1]['end_s']==200
