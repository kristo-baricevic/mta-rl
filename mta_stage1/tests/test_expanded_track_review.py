import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def test_track_names_do_not_conflate_divisions_or_invent_aliases():
    from review_expanded_tracks import matches
    assert matches('E2','IND-E-2','G')
    assert matches('04','IRT-M-4','1')
    assert not matches('04','BMT-M-4','1')
    assert not matches('D1','IND-E-1','G')
    assert not matches('EM','IND-E-2','G')
def test_numbered_track_suffix_can_include_a_letter():
    from review_expanded_tracks import matches
    assert matches('1A','IRT-V-1A','1')
    assert matches('4A','IRT-V-4A','1')
    assert not matches('1A','IRT-V-1','1')
    assert not matches('1A','BMT-V-1A','1')


def test_irt_padded_middle_track_label_is_not_a_missing_track():
    from review_expanded_tracks import matches
    assert matches('0M','IRT-J-M','4')
    assert not matches('0M','IRT-J-1','4')
    assert not matches('0M','BMT-J-M','4')

