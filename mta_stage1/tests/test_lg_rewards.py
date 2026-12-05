from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'experiments'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def test_hold_cost_counts_every_original_rider():
    from lg_passenger_rl import passenger_cost
    assert passenger_cost(120,10,100,150)==620
    assert passenger_cost(120,80,100,150)==4120


def test_schema_is_separate_from_train_speed_actions():
    from apex_dqn import observation_spec
    from lg_passenger_rl import TransferObservation
    from apex_dqn import encode
    obs=TransferObservation((8,30,0,80,20,600,1,0,0))
    assert len(encode(obs,'transfer_v1'))==9
    assert observation_spec('transfer_v1')[2]!=observation_spec('punctuality_v3')[2]


def test_wait_rule_does_not_hold_a_full_train_or_wait_beyond_limit():
    from lg_passenger_rl import TransferObservation,waiting_rule
    assert waiting_rule(TransferObservation((8,30,0,100,0,600,1,0,0)))==0
    assert waiting_rule(TransferObservation((8,100,0,5,95,600,1,0,0)))==0
    assert waiting_rule(TransferObservation((8,30,0,5,95,600,1,0,0)))==2
    assert waiting_rule(TransferObservation((0,0,2,5,95,600,1,0,0)))==1
    assert waiting_rule(TransferObservation((1,50,0,90,10,600,1,0,0)))==0


def test_hold_intercepts_request_keeps_boarding_open_and_is_bounded():
    from lg_passenger_rl import ControlledPassengers
    from passengers import PassengerGroup,TrainVisit
    e=ControlledPassengers()
    e.add_group(PassengerGroup('p',2,0,25,'x','G','t','end'))
    e.add_train(TrainVisit('t','G','x',0,20,100,stops=('end',)))
    e.choose_hold=lambda trip:40
    e.run(20)
    assert not e.trains['t'].requested
    e.run(30)
    assert e.trains['t'].load==2
    e.run(60)
    assert e.trains['t'].requested
    assert e.holds=={'t':60}


def test_invalid_hold_rejected():
    from lg_passenger_rl import ControlledPassengers
    from passengers import TrainVisit
    e=ControlledPassengers();e.add_train(TrainVisit('t','G','x',0,20,100))
    e.choose_hold=lambda trip:81
    with pytest.raises(ValueError):e.run(20)


def test_zero_hold_preserves_original_passenger_events_at_exact_departure():
    from lg_passenger_rl import ControlledPassengers
    from live_passengers import ExternalPassengers
    from passengers import PassengerGroup,TrainVisit
    engines=[ExternalPassengers(),ControlledPassengers()]
    for e in engines:
        e.add_group(PassengerGroup('p',2,0,20,'x','G','t','end'))
        e.add_train(TrainVisit('t','G','x',0,20,100,stops=('end',)))
        e.run(40)
    assert engines[0].timeline==engines[1].timeline
    assert engines[1].summary()['missed_connections']==2


def test_hold_gates_actual_departure_but_not_later_stops():
    from lg_passenger_rl import HoldingBridge
    from passengers import PassengerGroup,TrainVisit
    from live_passengers import IncomingTransfer
    from types import SimpleNamespace
    bridge=HoldingBridge([IncomingTransfer('in','x',PassengerGroup('p',2,0,30,'x','G','t','end'))],
                         [TrainVisit('t','G','x',0,20,100,stops=('end',))])
    task=SimpleNamespace(label='service:t:1',earliest=20)
    bridge.sim=SimpleNamespace(engine=SimpleNamespace(pending={'v':(task,0)},event=lambda *a:None))
    bridge.engine.choose_hold=lambda trip:40
    bridge.stop('t','x',0,20);bridge.advance(20)
    assert task.earliest==60
    bridge.engine.trains['t'].closed=True
    task.earliest=20
    bridge.advance(20)
    assert task.earliest==20


def test_transfer_checkpoint_cannot_load_as_speed_policy(tmp_path):
    from apex_dqn import Learner,Config
    learner=Learner(Config(observation_version='transfer_v1'))
    path=tmp_path/'transfer.pt';learner.save(path)
    with pytest.raises(ValueError,match='version mismatch'):
        Learner.load(path,expected_observation_version='punctuality_v3')
