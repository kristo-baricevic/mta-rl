import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def test_approved_profiles_cover_connecting_services_without_replacing_l():
    from expanded_operating import load_profiles,vehicle_settings
    from data_core import SERVICES,validate_parameter
    import pytest
    config=load_profiles()
    assert set(config['service_classes'])==set(SERVICES)-{'L'}
    for profile in config['classes'].values():
        assert all(not validate_parameter(p) for p in profile['parameters'])
    assert vehicle_settings('G')['length']==91.44
    assert vehicle_settings('G')['boarding_rate']==7.5
    assert vehicle_settings('1')['capacity']==1100
    with pytest.raises(ValueError,match='frozen'):vehicle_settings('L')


def test_demand_generation_preserves_small_rates_reproducibly():
    from generate_demand import sample_hour
    rows=[dict(origin_station_complex_id=1,destination_station_complex_id=2,
        estimated_average_ridership=.4,coverage='both_endpoints_modeled'),
        dict(origin_station_complex_id=2,destination_station_complex_id=3,
        estimated_average_ridership=100,coverage='outside_destination')]
    a=sample_hour(rows,'2026-11-16',8,seed=20261121)
    b=sample_hour(list(reversed(rows)),'2026-11-16',8,seed=20261121)
    assert a==b
    assert a['source_expected_in_scope']==.4 and a['source_expected_outside']==100
    # Fractional source rates are probabilities, not rounded head counts.
    samples=[sample_hour(rows,'2026-11-16',8,seed=i)['generated_passengers'] for i in range(1000)]
    assert 300<sum(samples)<500


def test_generated_arrivals_stay_in_the_declared_hour_and_retain_each_person():
    from generate_demand import sample_hour
    from datetime import datetime
    rows=[dict(origin_station_complex_id=1,destination_station_complex_id=2,
        estimated_average_ridership=100,coverage='both_endpoints_modeled')]
    result=sample_hour(rows,'2026-11-16',23,seed=7)
    start=datetime.fromisoformat('2026-11-16T23:00:00-05:00').timestamp()
    assert result['generated_passengers']==sum(r['count'] for r in result['demand'])
    assert len({r['id'] for r in result['demand']})==len(result['demand'])
    assert all(start<=r['arrival_s']<start+3600 for r in result['demand'])
