"""Full OD inputs retain fractional demand and explicitly classify boundaries."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def rows():
    return [dict(day_of_week='Monday',hour_of_day='8',origin_station_complex_id='1',
        destination_station_complex_id=str(d),estimated_average_ridership=v)
        for d,v in [(2,'0.25'),(3,'1.75')]]


def test_fractional_demand_and_outside_destinations_are_preserved():
    from expanded_demand import normalize
    got=normalize(rows(),{1,2},'Monday',8,2,'2.0')
    assert [r['coverage'] for r in got]==['both_endpoints_modeled','outside_destination']
    assert sum(r['estimated_average_ridership'] for r in got)==2
    assert got[0]['estimated_average_ridership']==.25


@pytest.mark.parametrize('problem',['duplicate','missing','wrong_hour','negative','nan','sum'])
def test_incomplete_or_invalid_download_is_rejected(problem):
    from expanded_demand import normalize
    x=rows();total='2.0'
    if problem=='duplicate':x[1]=x[0].copy()
    elif problem=='missing':x.pop()
    elif problem=='wrong_hour':x[0]['hour_of_day']='9'
    elif problem=='negative':x[0]['estimated_average_ridership']='-1'
    elif problem=='nan':x[0]['estimated_average_ridership']='NaN'
    elif problem=='sum':total='3'
    with pytest.raises(ValueError):normalize(x,{1,2},'Monday',8,2,total)
