import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def test_platform_match_uses_station_chain_and_track_not_name_alone():
    from expanded_platforms import match_length
    records=[dict(division='IND',chain='E',station_name='21st Street',platform=dict(track='E1',len_ft=660)),
        dict(division='IND',chain='D',station_name='21st Street',platform=dict(track='D1',len_ft=400))]
    got=match_length('21 St','IND-E-1','S',records)
    assert got['length_m']==201.168 and got['source_indices']==[0]


def test_conflicting_or_missing_track_lengths_remain_explicit():
    from expanded_platforms import match_length
    records=[dict(division='IND',chain='E',station_name='Court Square',platform=dict(track='E1',len_ft=n)) for n in (658,500)]
    assert match_length('Court Sq','IND-E-1','S',records)['length_m'] is None
    assert match_length('Court Sq','IND-E-2','N',records)['length_m'] is None


def test_single_island_platform_record_applies_to_both_faces_but_not_separate_platforms():
    from expanded_platforms import match_length
    record=dict(division='IND',chain='E',station_name='21st Street',platform=dict(platform='1 of 1',len_ft=661.5))
    assert match_length('21 St','IND-E-2','N',[record])['length_m']==661.5*.3048
    record['platform']['platform']='1 of 2'
    assert match_length('21 St','IND-E-2','N',[record])['length_m'] is None


def test_direction_named_platform_does_not_need_a_duplicate_track_number():
    from expanded_platforms import match_length
    rows=[dict(division='IRT',chain='B',station_name='79th Street',
        platform=dict(dir=d,len_ft=n,platform=f'{i} of 2')) for i,(d,n) in enumerate([('SB',525.33),('NB',525.67)],1)]
    assert match_length('79 St','IRT-B-4','N',rows)['length_m']==525.67*.3048


def test_open_doors_fit_without_shortening_the_train():
    from expanded_platforms import fit_stop
    got=fit_stop(centre=500,platform_length=179,part_length=2000,train_length=182.88,
        open_fraction=1,direction=1,end_door_allowance=2.5)
    assert got['centre_m']==500 and got['train_length_m']==182.88
    assert got['door_span_m']==177.88
    short=fit_stop(centre=500,platform_length=106.68,part_length=2000,train_length=155.448,
        open_fraction=.5,direction=-1,end_door_allowance=2.5)
    assert short['centre_m']==500+155.448/4
    assert short['rate_factor']==.5 and short['train_length_m']==155.448
    assert fit_stop(centre=500,platform_length=50,part_length=2000,train_length=155.448,
        open_fraction=.5,direction=1,end_door_allowance=2.5)['centre_m'] is None


def test_latest_platform_extension_is_preserved_as_station_level_evidence():
    from expanded_platforms import station_evidence,match_length
    stations=[dict(division='IRT',chain='BB',name='207th Street',status='active',platform_history=[
        dict(type='original',length_ft=350),dict(type='extension',year=1948,length_ft=514)])]
    rows=station_evidence(stations)
    assert rows[0]['platform']['len_ft']==514
    assert rows[0]['platform']['station_wide']
    assert match_length('207 St','IRT-BB-1','S',rows)['length_m']==514*.3048
    # Explicit directional evidence takes priority over the station-wide record.
    rows.append(dict(division='IRT',chain='BB',station_name='207th Street',platform=dict(track='1',len_ft=515)))
    assert match_length('207 St','IRT-BB-1','S',rows)['length_m']==515*.3048


def test_unmeasured_later_extension_does_not_reuse_original_short_platform():
    from expanded_platforms import station_evidence
    station=dict(division='BMT',chain='J',name='Myrtle Ave',platform_history=[
        dict(type='original',length_ft=250),
        dict(type='extension',year=1914,modes=[dict(mode='Track 1 (SB)',length_ft=551)])])
    assert station_evidence([station])==[]
    station['platform_history'].append(dict(type='extension',year=1930,length_ft=560))
    assert station_evidence([station])[0]['platform']['len_ft']==560
    station['platform_history'].append(dict(type='extension',year=1950))
    assert station_evidence([station])==[]


def test_station_name_aliases_keep_the_physical_line_context():
    from expanded_platforms import match_length
    rows=[dict(division='IRT',chain='BB',station_name='110th Street',
        platform=dict(station_wide=True,len_ft=519))]
    assert match_length('Cathedral Pkwy (110 St)','IRT-BB-1','S',rows)['length_m']==519*.3048
    assert match_length('Cathedral Pkwy (110 St)','IND-A-1','S',rows)['length_m'] is None


def test_normalized_names_preserve_numbered_parentheses_but_not_level_notes():
    from expanded_platforms import name_key
    assert name_key('Cathedral Pkwy (110 St)')==name_key('Cathedral Parkway-110th Street')
    assert name_key('Jackson Hts-Roosevelt Av')==name_key('Jackson Heights-Roosevelt Avenue (Lower)')
    assert name_key('47-50 Sts-Rockefeller Ctr')==name_key('47th-50th Streets-Rockefeller Center')
def test_named_track_takes_precedence_over_service_direction_and_generic_row():
    from expanded_platforms import match_length
    records=[dict(division='IRT',chain='W',station_name='Gun Hill Road',
                  platform=dict(track='2/3',len_ft=542)),
             dict(division='IRT',chain='W',station_name='Gun Hill Road',
                  platform=dict(dir='NB',len_ft=362))]
    for direction in ('N','S'):
        got=match_length('Gun Hill Rd','IRT-W-3',direction,records)
        assert got['length_m']==542*.3048
        assert got['source_indices']==[0]


def test_explicit_terminal_track_is_not_rejected_by_overall_service_direction():
    from expanded_platforms import match_length
    rows=[dict(division='IND',chain='A',station_name='Example',
               platform=dict(track='3',dir='SB',len_ft=600))]
    assert match_length('Example','IND-A-3','N',rows)['length_m']==600*.3048


def test_source_track_punctuation_and_chain_identity_are_preserved():
    from expanded_platforms import match_length
    rows=[dict(division='IND',chain='A',station_name='Example',platform=dict(track=track,len_ft=length))
          for track,length in [('A-1/A-3',660),('B-1/B-3',700),('A-4/A-2',679)]]
    assert match_length('Example','IND-A-1','S',rows)['candidate_lengths_m']==[660*.3048]
    assert match_length('Example','IND-A-4','N',rows)['candidate_lengths_m']==[679*.3048]
    rows=[dict(division='BMT',chain='J',station_name='Example',platform=dict(track='3/4',len_ft=545,dir='SB'))]
    assert match_length('Example','BMT-J-3/4','N',rows)['length_m']==545*.3048
    rows=[dict(division='IRT',chain='MV',station_name='Example',platform=dict(track='A',len_ft=350))]
    assert match_length('Example','IRT-MV-A','S',rows)['length_m']==350*.3048


def test_approved_fallback_preserves_measurements_and_reports_why_used():
    from expanded_platforms import choose_length
    matched=dict(length_m=201.,candidate_lengths_m=[201.],status='matched_historical_length')
    assert choose_length(matched,'IND',177.88)['length_m']==201.
    conflict=dict(length_m=None,candidate_lengths_m=[182.88,183.7944],status='conflicting_source_lengths')
    got=choose_length(conflict,'BMT',177.88)
    assert got['length_m']==182.88 and got['length_basis']=='shortest_reported_all_fit'
    short=dict(length_m=130.,candidate_lengths_m=[130.],status='matched_historical_length')
    got=choose_length(short,'BMT',141.304)
    assert got['length_m']==185. and got['source_candidate_lengths_m']==[130.]
    assert got['length_basis']=='approved_nominal_fallback' and got['fallback_reason']=='reported_length_does_not_fit'
    missing=dict(length_m=None,candidate_lengths_m=[],status='missing_source_match')
    assert choose_length(missing,'IRT',150.448)['length_m']==160.

