"""A train leaving a track must not keep following its unused continuation."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from physical_core import Protection,Route

@pytest.mark.parametrize('reverse',[False,True])
def test_branch_releases_junction_when_rear_clears_used_track(reverse):
    protection=Protection({'a':1000,'b':1000},
        {'junction':{'parts':[],'mainline_intervals_m':{'a':[0,900]}}},
        length=100,margin=0)
    a,b=(800,700) if reverse else (100,200)
    route=Route([
        dict(part_id='a',from_m=a,to_m=b,length_m=100,speed_cap_m_s=10),
        dict(part_id='b',from_m=0,to_m=300,length_m=300,speed_cap_m_s=10),
    ],protection)
    junction=('switch','junction')
    assert junction in route.remaining(149)
    assert junction not in route.remaining(151)
    for x in range(401):
        assert route.body_resources(x)<=route.remaining(x)

def test_real_canarsie_yard_entry_clears_terminal_before_reversing():
    from run_physical_baseline import LBaseline
    sim=LBaseline()
    for slot in sim.slots:
        for name in slot['entry_movement_ids']:
            route=Route(sim.paths[name]['phases'][0]['segments'],sim.engine.p)
            terminal={r for r in route.remaining(route.distance) if r[:2]==('switch','canarsie_throat')}
            assert not terminal,(name,terminal)
            assert route.body_resources(route.distance)<=route.remaining(route.distance)

def test_research_paths_keep_body_protection_at_piece_and_clearance_boundaries():
    from run_physical_baseline import LBaseline
    sim=LBaseline()
    for movement in sim.paths.values():
        for phase in movement['phases']:
            route=Route(phase['segments'],sim.engine.p)
            boundaries=[0.,route.distance];cursor=0.
            for segment in phase['segments']:
                cursor+=segment['length_m'];boundaries.append(cursor)
            boundaries.extend(x for span in route.spans.values() for x in span)
            for boundary in boundaries:
                for offset in [-75.001,-74.999,-.001,0,.001,74.999,75.001]:
                    x=boundary+offset
                    if 0<=x<=route.distance:
                        assert route.body_resources(x)<=route.remaining(x),(movement['movement_id'],x)
