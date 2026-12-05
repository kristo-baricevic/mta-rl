"""Selection is based on scheduled service, never on controller outcomes."""
import hashlib
import json
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))


def inputs(tmp_path):
    schedule = tmp_path / 'schedule'
    assigned = tmp_path / 'assigned'
    schedule.mkdir()
    assigned.mkdir()
    trips, rows, complexes, parts = [], [], {}, []
    # Literal expectations: six included, sixteen excluded. Midnight itself
    # must not disqualify an ordinary ten-minute journey.
    for name, count, ready, arrival in [
        ('short', 2, 0, 100), ('boundary', 3, 0, 7200),
        ('long', 5, 0, 7201), ('overnight', 7, 0, 12 * 3600),
        ('unsupported', 4, 0, None),
        ('midnight', 1, 24 * 3600 - 300, 24 * 3600 + 300),
    ]:
        origin, destination = name + '-o', name + '-d'
        complexes[origin] = origin
        complexes[destination] = destination
        legs = []
        if arrival is not None:
            trips.append(dict(id=name, service='L', stops=[
                dict(platform=origin, arrival_s=ready, departure_s=ready),
                dict(platform=destination, arrival_s=arrival, departure_s=arrival)]))
            legs = [dict(service='L', origin=origin, destination=destination, intended_trip=name)]
        rows.append(dict(id=name, count=count, arrival_s=float(ready), origin=origin,
                         destination=destination, legs=legs, walking_s=[], walking_estimate_s=[],
                         scheduled_arrival_s=arrival,
                         unresolved_reason='No scheduled journey' if arrival is None else None))
    leg = pa.struct([(k, pa.string()) for k in ('service', 'origin', 'destination', 'intended_trip')])
    schema = pa.schema([('id', pa.string()), ('count', pa.int64()), ('arrival_s', pa.float64()),
                        ('origin', pa.string()), ('destination', pa.string()), ('legs', pa.list_(leg)),
                        ('walking_s', pa.list_(pa.float64())), ('walking_estimate_s', pa.list_(pa.float64())),
                        ('scheduled_arrival_s', pa.float64()), ('unresolved_reason', pa.string())])
    for row in rows:
        path = assigned / (row['id'] + '.parquet')
        pq.write_table(pa.Table.from_pylist([row], schema=schema), path)
        parts.append(dict(destination=row['destination'], passengers=row['count'],
                          unassigned_passengers=row['count'] if row['unresolved_reason'] else 0,
                          file=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    settings = dict(start_s=0, end_s=27 * 3600, approved_for_route_assignment=True,
                    platform_complexes=complexes, walking_links=[])
    (schedule / 'inputs.json').write_text(json.dumps(settings))
    pq.write_table(pa.Table.from_pylist(trips), schedule / 'trips.parquet')
    from passenger_routes import RULE
    (assigned / 'inputs.json').write_text(json.dumps(dict(rule=RULE, files={
        str(p): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (schedule / 'inputs.json', schedule / 'trips.parquet')})))
    (assigned / 'manifest.json').write_text(json.dumps(dict(
        complete=True, rule=RULE, requested_passengers=22, unassigned_passengers=4,
        destinations=parts)))
    return schedule, assigned


def test_selection_keeps_reasonable_journeys_and_accounts_for_every_exclusion(tmp_path):
    from select_study_demand import build
    schedule, assigned = inputs(tmp_path)
    before = {p: p.read_bytes() for p in assigned.iterdir()}
    report = build(schedule, assigned, tmp_path / 'selected')
    assert report['source_passengers'] == 22
    assert report['included_passengers'] == 6
    assert report['excluded_passengers'] == 16
    assert report['excluded_by_reason'] == {'no_outgoing_selected_service': 4, 'scheduled_journey_over_limit': 12}
    assert report['ready'] is True
    manifest = json.loads((tmp_path / 'selected' / 'manifest.json').read_text())
    kept, excluded = [], []
    for part in manifest['destinations']:
        kept.extend(pq.read_table(tmp_path / 'selected' / part['file']).to_pylist())
    for part in report['exclusions']:
        excluded.extend(pq.read_table(tmp_path / 'selected' / part['file']).to_pylist())
    assert {r['id'] for r in kept} == {'short', 'boundary', 'midnight'}
    assert {r['id'] for r in excluded} == {'long', 'overnight', 'unsupported'}
    assert sum(r['count'] for r in kept + excluded) == 22
    assert all(p.read_bytes() == data for p, data in before.items())
    from audit_assigned_routes import build as audit
    assert audit(schedule, tmp_path / 'selected', tmp_path / 'audit.json')['ready']


def test_short_timetable_is_an_error_not_a_passenger_exclusion(tmp_path):
    from select_study_demand import build
    schedule, assigned = inputs(tmp_path)
    settings = json.loads((schedule / 'inputs.json').read_text())
    settings['end_s'] = 25 * 3600
    (schedule / 'inputs.json').write_text(json.dumps(settings))
    signature = json.loads((assigned / 'inputs.json').read_text())
    signature['files'][str(schedule / 'inputs.json')] = hashlib.sha256((schedule / 'inputs.json').read_bytes()).hexdigest()
    (assigned / 'inputs.json').write_text(json.dumps(signature))
    with pytest.raises(ValueError, match='lookahead'):
        build(schedule, assigned, tmp_path / 'selected')
    assert not (tmp_path / 'selected' / 'manifest.json').exists()


def test_changed_source_cannot_be_reclassified_as_out_of_scope(tmp_path):
    from select_study_demand import build
    schedule, assigned = inputs(tmp_path)
    path = assigned / 'short.parquet'
    rows = pq.read_table(path).to_pylist()
    rows[0]['scheduled_arrival_s'] = 999999
    pq.write_table(pa.Table.from_pylist(rows), path)
    with pytest.raises(ValueError, match='changed'):
        build(schedule, assigned, tmp_path / 'selected')


def test_selection_rejects_invalid_journey_even_if_source_hash_matches(tmp_path):
    from select_study_demand import build
    schedule, assigned = inputs(tmp_path)
    path = assigned / 'long.parquet'
    table = pq.read_table(path)
    rows = table.to_pylist()
    rows[0]['scheduled_arrival_s'] = 999999
    pq.write_table(pa.Table.from_pylist(rows, schema=table.schema), path)
    manifest = json.loads((assigned / 'manifest.json').read_text())
    for part in manifest['destinations']:
        if part['file'] == path.name:
            part['sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    (assigned / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='arrival'):
        build(schedule, assigned, tmp_path / 'selected')


def test_missing_route_is_not_excluded_when_independent_check_finds_service(tmp_path):
    from select_study_demand import build
    schedule, assigned = inputs(tmp_path)
    path = assigned / 'short.parquet'
    table = pq.read_table(path)
    rows = table.to_pylist()
    rows[0].update(legs=[], scheduled_arrival_s=None, unresolved_reason='Routing failed')
    pq.write_table(pa.Table.from_pylist(rows, schema=table.schema), path)
    manifest = json.loads((assigned / 'manifest.json').read_text())
    manifest['unassigned_passengers'] = 6
    for part in manifest['destinations']:
        if part['file'] == path.name:
            part.update(unassigned_passengers=2, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    (assigned / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='Missing itinerary'):
        build(schedule, assigned, tmp_path / 'selected')
    assert not (tmp_path / 'selected' / 'manifest.json').exists()


def test_selection_cannot_use_a_different_schedule_from_route_assignment(tmp_path):
    from select_study_demand import build
    schedule, assigned = inputs(tmp_path)
    settings = json.loads((schedule / 'inputs.json').read_text())
    settings['end_s'] += 86400
    (schedule / 'inputs.json').write_text(json.dumps(settings))
    with pytest.raises(ValueError, match='different timetable'):
        build(schedule, assigned, tmp_path / 'selected')
