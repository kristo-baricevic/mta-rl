import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from physical_core import Protection,Route


def test_exact_parking_boundaries_preserve_clearance_without_grid_overlap():
    # Two 155.448 m trains separated by the approved 25 m gap. Their
    # protection intervals meet at 180.448 m, inside a coarse 25 m cell.
    p=Protection({'yard':500},{},length=155.448,margin=25,cell=25,
                 cell_boundaries={'yard':[0,180.448,360.896,500]})
    p.park('a','yard',90.224)
    assert p.can_acquire('b',p.parked('yard',270.672))
    assert not p.can_acquire('b',p.parked('yard',260.672))


def test_route_release_uses_actual_boundary_coordinates():
    p=Protection({'yard':1000},{},length=100,margin=0,
                 cell_boundaries={'yard':[0,180,500,1000]})
    route=Route([dict(part_id='yard',from_m=50,to_m=900,length_m=850,speed_cap_m_s=10)],p)
    assert route.spans[('cell','yard',0)][1]==pytest.approx(180)
    assert ('cell','yard',0) not in route.remaining(181)


def test_invalid_boundaries_are_rejected():
    with pytest.raises(ValueError):Protection({'a':100},{},cell_boundaries={'a':[0,80,70,100]})


def test_a_branch_exit_does_not_reserve_unused_track_beyond_the_join():
    p=Protection({'branch':250,'ladder':500},{},length=155.448,margin=25,
        cell_boundaries={'ladder':[0,25,43.005931,50,75,100,125,150,175,200,225,500]},path_local_margin=True)
    p.park('stored','ladder',133.229931)
    route=Route([dict(part_id='branch',from_m=90.224,to_m=0,length_m=90.224,speed_cap_m_s=4),
                 dict(part_id='ladder',from_m=43.005931,to_m=0,length_m=43.005931,speed_cap_m_s=4),
                 dict(part_id='branch',from_m=0,to_m=150,length_m=150,speed_cap_m_s=4)],p,'moving')
    assert not any(r[0]=='cell' and r[1]=='ladder' and p.cell_bounds('ladder',r[2])[0]>=43.005931 for r in route.resources)
