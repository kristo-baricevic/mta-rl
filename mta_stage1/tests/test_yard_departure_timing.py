import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from expanded_baseline import initial_put_in_start

def test_measured_travel_allowance_moves_only_the_empty_departure():
    departure=1000
    assert initial_put_in_start(0,departure,200,10)==790
    assert initial_put_in_start(0,departure,200,10,120)==670
    assert departure==1000
    assert initial_put_in_start(700,departure,200,10,120)==700

@pytest.mark.parametrize('advance',[-1,float('nan'),float('inf')])
def test_invalid_allowance_is_rejected(advance):
    with pytest.raises(ValueError):initial_put_in_start(0,1000,200,10,advance)
