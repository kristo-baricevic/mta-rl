import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from initial_terminal_positions import initial_terminal_positions


def fixture():
    endpoints=[dict(id='out',point=dict(part_id='a',centre_m=200,direction=1)),
               dict(id='in',point=dict(part_id='b',centre_m=200,direction=-1)),
               dict(id='same',point=dict(part_id='a',centre_m=200,direction=1))]
    trips=[dict(id='first',origin='out',destination='in',vehicle_class='short',departure_s=100,arrival_s=200),
           dict(id='second',origin='same',destination='in',vehicle_class='long',departure_s=110,arrival_s=210)]
    return endpoints,trips,{'short':{'length':100},'long':{'length':150}}


def test_shared_terminal_position_is_counted_once_and_only_for_first_trip():
    endpoints,trips,classes=fixture()
    slots=initial_terminal_positions(endpoints,trips,classes,margin=25,preparation_s=120)
    assert len(slots)==1
    assert slots[0]['initial_moves'][0]['eligible_trip_ids']==['first']
    assert slots[0]['purpose']=='initial_first_departure_only_not_intermediate_or_final_storage'


def test_an_earlier_arrival_prevents_parking_in_its_way():
    endpoints,trips,classes=fixture()
    trips.append(dict(id='incoming',origin='in',destination='out',vehicle_class='short',departure_s=10,arrival_s=90))
    slots=initial_terminal_positions(endpoints,trips,classes,margin=25,preparation_s=120)
    assert all(s['part_id']!='a' for s in slots)


def test_a_through_train_also_prevents_initial_parking():
    endpoints,trips,classes=fixture()
    passages=[dict(part_id='a',lo_m=0,hi_m=500,time_s=50)]
    slots=initial_terminal_positions(endpoints,trips,classes,margin=25,preparation_s=120,passages=passages)
    assert not slots
