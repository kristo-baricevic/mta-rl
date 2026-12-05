"""Final punctuality must not conceal intermediate delays or missing stops."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'experiments'))

def test_station_metrics_keep_early_late_and_missing_arrivals_separate():
    from compare_station_arrivals import compare_rows
    schedule={('trip','middle'):100.,('trip','end'):200.,('missing','end'):300.}
    baseline=[dict(instance_id='trip',stop_id='middle',arrival_s=95.),
              dict(instance_id='trip',stop_id='end',arrival_s=200.)]
    policy=[dict(instance_id='trip',stop_id='middle',arrival_s=125.),
            dict(instance_id='trip',stop_id='end',arrival_s=200.)]
    result,rows=compare_rows(schedule,baseline,policy)
    assert result['expected_stops']==3
    assert result['policy']['missing']==1
    assert result['policy']['within_one_minute']==2
    assert result['policy']['mean_lateness_s']==12.5
    assert result['baseline']['mean_signed_error_s']==-2.5
    assert result['matched_actual_arrivals']==1
    assert result['policy_later']==1
    assert len(rows)==3

def test_duplicate_stop_records_are_rejected():
    from compare_station_arrivals import compare_rows
    row=dict(instance_id='trip',stop_id='end',arrival_s=200.)
    with pytest.raises(ValueError,match='Duplicate'):
        compare_rows({('trip','end'):200.},[row],[row,row])
