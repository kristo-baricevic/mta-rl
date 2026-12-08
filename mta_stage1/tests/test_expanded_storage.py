import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from expanded_storage import reserve,available,storage_options


def test_shared_storage_cannot_be_double_booked():
    calendar={}
    reserve(calendar,'one',10,20,'A')
    assert not available(calendar,'one',15,25)
    assert available(calendar,'one',20,30)
    assert available(calendar,'other',15,25)


def test_storage_requires_enough_time_for_both_physical_movements():
    entry=[dict(id='in',to_slot='slot',planning_seconds=100)]
    exits={'slot':dict(id='out',planning_seconds=150)}
    assert storage_options(entry,exits,{},arrival_s=0,departure_s=200)==[]
    rows=storage_options(entry,exits,{},arrival_s=0,departure_s=300)
    assert rows[0]['park_start_s']==100 and rows[0]['park_end_s']==150
    assert rows[0]['entry_id']=='in' and rows[0]['exit_id']=='out'


def test_occupied_slot_is_rejected_even_when_the_paths_fit():
    entry=[dict(id='in',to_slot='slot',planning_seconds=100)]
    exits={'slot':dict(id='out',planning_seconds=150)}
    assert not storage_options(entry,exits,{'slot':[(50,200,'other')]},arrival_s=0,departure_s=300)


def test_storage_prefers_a_siding_over_a_shared_exit():
    from expanded_storage import storage_options
    entries=[dict(id='lead-in',to_slot='lead',planning_seconds=10,access_obstructions=4),
             dict(id='siding-in',to_slot='siding',planning_seconds=20,access_obstructions=0)]
    exits={s:dict(id=s+'-out',planning_seconds=10) for s in ['lead','siding']}
    assert storage_options(entries,exits,{},arrival_s=0,departure_s=100)[0]['slot_id']=='siding'


def test_access_ranking_counts_other_exits_not_own_exit(tmp_path):
    import json
    import pyarrow as pa
    import pyarrow.parquet as pq
    from rank_storage_access import build
    fleet=tmp_path/'fleet';timings=tmp_path/'timings';source=tmp_path/'paths'
    for p in [fleet,timings,source]:p.mkdir()
    (fleet/'initial_position_candidates.json').write_text(json.dumps([
        dict(id='lead',part_id='track',protected_from_m=100,protected_to_m=200),
        dict(id='siding',part_id='side',protected_from_m=0,protected_to_m=100)]))
    rows=[dict(id='exit',kind='put_in',file='paths.json',from_slot='siding',to_slot=None),
          dict(id='enter',kind='lay_up',file='paths.json',from_slot=None,to_slot='lead')]
    pq.write_table(pa.Table.from_pylist(rows),timings/'timings.parquet')
    (timings/'manifest.json').write_text(json.dumps(dict(source_directory=str(source))))
    (source/'paths.json').write_text(json.dumps([dict(id='exit',phases=[dict(segments=[
        dict(part_id='side',from_m=50,to_m=100),dict(part_id='track',from_m=0,to_m=300)])])]))
    out=tmp_path/'ranked';build(fleet,timings,out)
    assert json.loads((out/'access_audit.json').read_text())=={'lead':['siding']}
    assert next(r for r in pq.read_table(out/'timings.parquet').to_pylist() if r['id']=='enter')['access_obstructions']==1


def test_access_clearance_blocks_back_slot_when_front_slot_is_occupied():
    from expanded_storage import available,reserve,reserve_access,storage_options
    entries=[
        dict(id='in-back',to_slot='slot_back',planning_seconds=50,access_obstructions=0),
        dict(id='in-alt',to_slot='slot_alt',planning_seconds=80,access_obstructions=0),
    ]
    exits={
        'slot_back':dict(id='out-back',planning_seconds=50),
        'slot_alt':dict(id='out-alt',planning_seconds=80),
    }
    blockers={'in-back':('slot_front',),'out-back':('slot_front',)}
    calendar={};blocked={}
    # Sleeping train occupies front slot across the entire interval
    reserve(calendar,'slot_front',0,1000,'V_sleep')
    opts=storage_options(entries,exits,calendar,arrival_s=100,departure_s=500,movement_blockers=blockers,blocked=blocked)
    assert [o['slot_id'] for o in opts]==['slot_alt']
    # Symmetric LIFO check: if back slot is booked first, front slot cannot overlap entry or exit windows
    cal2={};blk2={}
    reserve(cal2,'slot_back',200,400,'V_back',blocked=blk2)
    reserve_access(blk2,('slot_front',),150,200,'V_back')
    reserve_access(blk2,('slot_front',),400,450,'V_back')
    assert not available(cal2,'slot_front',180,300,blocked=blk2)
    assert not available(cal2,'slot_front',300,420,blocked=blk2)
    assert available(cal2,'slot_front',210,390,blocked=blk2)


def test_storage_prefers_buffered_slot_over_tight_turnover():
    from expanded_storage import reserve,storage_options
    entries=[
        dict(id='in-tight',to_slot='slot_tight',planning_seconds=100,access_obstructions=0),
        dict(id='in-open',to_slot='slot_open',planning_seconds=140,access_obstructions=0),
    ]
    exits={
        'slot_tight':dict(id='out-tight',planning_seconds=100),
        'slot_open':dict(id='out-open',planning_seconds=140),
    }
    calendar={}
    # Another train sleeps in slot_tight starting 30 minutes (1800s) after our departure.
    reserve(calendar,'slot_tight',2800,25000,'V_sleep')
    opts=storage_options(entries,exits,calendar,arrival_s=0,departure_s=1100)
    assert opts[0]['slot_id']=='slot_open'


def test_storage_prefers_short_pullout_near_next_departure_over_short_layup():
    from expanded_storage import storage_options
    entries=[
        dict(id='in-near-prev',to_slot='yard_far_from_next',planning_seconds=300,access_obstructions=0),
        dict(id='in-near-next',to_slot='yard_near_next',planning_seconds=2600,access_obstructions=0),
    ]
    exits={
        'yard_far_from_next':dict(id='out-far',planning_seconds=2500),
        'yard_near_next':dict(id='out-near',planning_seconds=400),
    }
    opts=storage_options(entries,exits,{},arrival_s=0,departure_s=20000)
    assert opts[0]['slot_id']=='yard_near_next'


def test_storage_prefers_local_yard_over_cross_borough_deadhead_for_turnover_buffer():
    """A 1-hour turnover buffer in a local yard must beat a 35-min cross-borough deadhead."""
    from expanded_storage import reserve,storage_options
    entries=[
        dict(id='in-local',to_slot='local_yard',planning_seconds=300,access_obstructions=0),
        dict(id='in-far',to_slot='far_yard',planning_seconds=2100,access_obstructions=0),
    ]
    exits={
        'local_yard':dict(id='out-local',planning_seconds=500),
        'far_yard':dict(id='out-far',planning_seconds=2100),
    }
    calendar={}
    # Another train leaves local_yard 30 minutes (1800s) before our lay-up arrives.
    reserve(calendar,'local_yard',0,5500,'V_prev')
    opts=storage_options(entries,exits,calendar,arrival_s=7000,departure_s=30000)
    assert opts[0]['slot_id']=='local_yard'
