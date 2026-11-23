from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from platform_plan import plan_platforms

def row(name,start,end):
    return dict(instance_id=name,arrival_s=start,departure_s=end,costs=[28.53,0.])

def test_long_wait_uses_slow_platform_to_keep_fast_platform_available():
    rows=[row('long',0,100),row('a',10,20),row('b',30,40),row('c',50,60)]
    plan,unsupported=plan_platforms(rows)
    assert plan=={'long':0,'a':1,'b':1,'c':1}
    assert not unsupported
    assert plan_platforms(list(reversed(rows)))==(plan,unsupported)

def test_three_overlapping_trains_are_reported_not_given_conflicting_preferences():
    plan,unsupported=plan_platforms([row('a',0,100),row('b',10,80),row('c',20,60)])
    assert not plan
    assert unsupported==[['a','b','c']]

def test_separate_groups_choose_their_own_orientation():
    plan,unsupported=plan_platforms([row('a',0,10),row('b',10,20)])
    assert plan=={'a':1,'b':1}
    assert not unsupported
