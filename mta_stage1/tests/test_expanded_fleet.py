import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def fixture():
    trips=[dict(id='out',origin='A',destination='B',departure_s=100,arrival_s=200,vehicle_class='short'),
        dict(id='back',origin='B',destination='A',departure_s=240,arrival_s=340,vehicle_class='short'),
        dict(id='next',origin='A',destination='B',departure_s=380,arrival_s=480,vehicle_class='short')]
    slots=[dict(id='storage-A',vehicle_class='short',initial_moves=[dict(to_platform='A',duration_s=20,path_id='putin-A')])]
    turns=[dict(from_platform=p,to_platform=p,vehicle_class='short',duration_s=30,path_id='reverse-'+p) for p in ('A','B')]
    return trips,slots,turns


def test_offline_assignment_reuses_vehicle_across_trips():
    from expanded_fleet import assign_fleet
    trips,slots,turns=fixture();result=assign_fleet(trips,slots,turns,setup_s=0)
    assert result['fleet_size']==1 and len(result['assignments'])==3
    assert {r['vehicle_id'] for r in result['assignments']}=={'V0001'}
    assert [r['movement_id'] for r in result['assignments']]==['putin-A','reverse-B','reverse-A']
    assert result==assign_fleet(list(reversed(trips)),list(reversed(slots)),list(reversed(turns)),setup_s=0)


def test_no_invented_turnback_or_unlimited_storage():
    from expanded_fleet import assign_fleet
    trips,slots,turns=fixture()
    with pytest.raises(ValueError,match='back'):assign_fleet(trips,slots,[],setup_s=0)
    trips[1]['departure_s']=210
    with pytest.raises(ValueError,match='back'):assign_fleet(trips,slots,turns,setup_s=0)


def test_choose_earliest_available_compatible_train():
    from expanded_fleet import assign_fleet
    trips,slots,turns=fixture()
    trips.insert(1,dict(id='other',origin='A',destination='B',departure_s=101,arrival_s=205,vehicle_class='short'))
    slots.append(dict(slots[0],id='second-slot'))
    result=assign_fleet(trips,slots,turns,setup_s=0)
    assert result['fleet_size']==2
    assert next(r for r in result['assignments'] if r['trip_id']=='back')['vehicle_id']=='V0001'


def test_vehicle_class_and_initial_position_are_not_borrowed():
    from expanded_fleet import assign_fleet
    trips,slots,turns=fixture();slots[0]['vehicle_class']='long'
    with pytest.raises(ValueError,match='out'):assign_fleet(trips,slots,turns,setup_s=0)


def test_shared_slot_is_one_position_not_one_per_compatible_class():
    from expanded_fleet import assign_fleet
    trips,slots,turns=fixture()
    slots[0].pop('vehicle_class');slots[0]['compatible_classes']=['short','long']
    slots[0]['initial_moves'][0]['vehicle_class']='short'
    assert assign_fleet(trips,slots,turns,setup_s=0)['fleet_size']==1
    trips.insert(1,dict(trips[0],id='long',vehicle_class='long',departure_s=101))
    slots[0]['initial_moves'].append(dict(to_platform='A',duration_s=20,path_id='long-putin',vehicle_class='long'))
    with pytest.raises(ValueError,match='long'):assign_fleet(trips,slots,turns,setup_s=0)


def test_departure_variant_cannot_be_used_for_a_different_stopping_pattern():
    from expanded_fleet import assign_fleet
    trips,slots,turns=fixture();trips[1]['pattern_id']='express'
    turns[1]['to_pattern']='local'
    with pytest.raises(ValueError,match='back'):assign_fleet(trips,slots,turns,setup_s=0)


def test_initial_terminal_position_cannot_wait_for_an_unrelated_later_trip():
    from expanded_fleet import assign_fleet
    trips,slots,turns=fixture();slots[0]['initial_moves'][0]['eligible_trip_ids']=['different-trip']
    with pytest.raises(ValueError,match='out'):assign_fleet(trips,slots,turns,setup_s=0)


def test_reuse_at_the_departure_terminal_precedes_remote_repositioning():
    from expanded_fleet import assign_fleet
    trips=[dict(id='remote',origin='A',destination='C',departure_s=100,arrival_s=150,vehicle_class='short'),
           dict(id='local',origin='A',destination='B',departure_s=101,arrival_s=200,vehicle_class='short'),
           dict(id='next',origin='B',destination='A',departure_s=300,arrival_s=400,vehicle_class='short')]
    _,slots,_=fixture();slots.append(dict(slots[0],id='second'))
    turns=[dict(vehicle_class='short',from_platform='C',to_platform='B',duration_s=30,path_id='remote-move',local_terminal=False),
           dict(vehicle_class='short',from_platform='B',to_platform='B',duration_s=30,path_id='local-turn',local_terminal=True)]
    result=assign_fleet(trips,slots,turns,setup_s=0)
    assert result['assignments'][-1]['previous_trip_id']=='local'


def test_latest_local_reuse_turns_platform_train_instead_of_swapping_yard_trains():
    from expanded_fleet import assign_fleet
    trips=[
        dict(id='early_in',origin='A',destination='B',departure_s=100,arrival_s=200,vehicle_class='short'),
        dict(id='recent_in',origin='A',destination='B',departure_s=160,arrival_s=260,vehicle_class='short'),
        dict(id='out',origin='B',destination='A',departure_s=300,arrival_s=400,vehicle_class='short'),
    ]
    _,slots,turns=fixture()
    slots.append(dict(slots[0],id='second-slot'))
    fifo=assign_fleet(trips,slots,turns,setup_s=0,reuse_policy='earliest')
    lifo=assign_fleet(trips,slots,turns,setup_s=0,reuse_policy='latest_local')
    assert fifo['fleet_size']==2 and lifo['fleet_size']==2
    assert next(r for r in fifo['assignments'] if r['trip_id']=='out')['previous_trip_id']=='early_in'
    assert next(r for r in lifo['assignments'] if r['trip_id']=='out')['previous_trip_id']=='recent_in'


def test_latest_local_globally_optimizes_initial_yard_assignment():
    from expanded_fleet import assign_fleet
    trips=[
        dict(id='early_flexible',origin='A',destination='B',departure_s=3000,arrival_s=4000,vehicle_class='short'),
        dict(id='later_local',origin='C',destination='B',departure_s=3000,arrival_s=4000,vehicle_class='short'),
    ]
    slots=[
        dict(id='jamaica',vehicle_class='short',initial_moves=[
            dict(to_platform='A',duration_s=500,path_id='j-to-a'),
            dict(to_platform='C',duration_s=300,path_id='j-to-c'),
        ]),
        dict(id='coney',vehicle_class='short',initial_moves=[
            dict(to_platform='A',duration_s=600,path_id='c-to-a'),
            dict(to_platform='C',duration_s=2500,path_id='c-to-c'),
        ]),
    ]
    res=assign_fleet(trips,slots,[],setup_s=0,reuse_policy='latest_local')
    by_trip={a['trip_id']:a['movement_id'] for a in res['assignments']}
    # Global matching gives 'later_local' the nearby 'jamaica' slot (saving 2200s)
    # instead of letting 'early_flexible' greedily steal it to save 100s.
    assert by_trip['later_local']=='j-to-c'
    assert by_trip['early_flexible']=='c-to-a'
