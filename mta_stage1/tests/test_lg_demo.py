from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'experiments'))


def api():
    import importlib.util
    assert importlib.util.find_spec('lg_transfer_demo'), 'L–G composition is not implemented'
    import lg_transfer_demo
    return lg_transfer_demo


@pytest.fixture(scope='module')
def composed():
    env=api().environment('walk_180');env.reset();return env


def test_both_services_share_clock_but_have_no_train_connection(composed):
    sim=composed.sim
    assert sim.engine is sim.l.engine is sim.g.engine
    assert len(sim.engine.positions)==25+len(sim.g.inputs['trips'])
    assert len(sim.engine.positions)==len(sim.engine.initial_positions)
    assert {i.group.service_id for i in composed.passengers.incoming}=={'L','G'}
    assert {i.stop_id for i in composed.passengers.incoming}=={'L10S','G29N'}
    assert {v.visit.platform_id for v in composed.passengers.engine.trains.values()}=={'L10N','G29S'}
    assert not set(sim.l.parts)&{t['track'] for t in sim.g.inputs['trips']}


def test_scenarios_keep_same_intended_trains_and_change_declared_inputs():
    mod=api();sim=mod.LGDemo()
    base=mod.passengers(sim,'walk_180');slow=mod.passengers(sim,'walk_360')
    assert [i.group.intended_trip_id for i in base.incoming]==[i.group.intended_trip_id for i in slow.incoming]
    assert {i.group.walk_s for i in base.incoming}=={180}
    assert {i.group.walk_s for i in slow.incoming}=={360}
    full=mod.passengers(sim,'full_g')
    target=next(i.group.intended_trip_id for i in full.incoming if i.group.service_id=='G')
    later=sorted((t for t in full.visits if t.service_id=='G' and t.departure_s>=full.engine.trains[target].visit.departure_s),key=lambda t:t.departure_s)
    assert [t.capacity-t.initial_occupancy for t in later[:4]]==[0,0,3,100]
    assert sum(i.group.count for i in full.incoming)==14


def test_unrecognized_scenario_is_rejected():
    with pytest.raises(ValueError):api().environment('typo')
