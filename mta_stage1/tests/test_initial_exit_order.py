import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def test_late_train_moves_to_unused_bay_instead_of_blocking_an_early_exit():
    from initial_exit_order import improve_positions
    options={'early':[dict(slot='rear',start=0,path=[('rear',0,100),('lead',0,100)],part='rear',lo=0,hi=20)],
             'late':[dict(slot='lead',start=1000,path=[('lead',50,100)],part='lead',lo=40,hi=60),
                     dict(slot='bay',start=990,path=[('bay',50,100),('lead',100,200)],part='bay',lo=40,hi=60)]}
    result,changes=improve_positions({v:rows[0] for v,rows in options.items()},options)
    assert result['late']['slot']=='bay'
    assert result['early']['slot']=='rear'
    assert changes[0]['before_score']>changes[0]['after_score']
