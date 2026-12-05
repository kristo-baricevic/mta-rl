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
