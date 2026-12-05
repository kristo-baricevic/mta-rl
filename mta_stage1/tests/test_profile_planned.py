import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'experiments'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def test_short_profile_is_not_reported_as_required_measurement(tmp_path,monkeypatch):
    from profile_planned_training import profile
    from types import SimpleNamespace
    # This tests timing/reporting with adequate disk, independent of the host.
    # The real profiler still enforces the plan's 25% reserve.
    monkeypatch.setattr('profile_planned_training.shutil.disk_usage',lambda path:SimpleNamespace(total=100,free=50))
    spec=dict(kind='mini',observation_version='plan_v1',reward_mode='stop')
    manifest=dict(purpose='development',training_budget=5256,workers=1,seed=7,
        **{p:[dict(id=p,spec=spec)] for p in ('training','validation','testing')})
    results=profile(manifest,tmp_path/'profile',seconds=.01,counts=(1,))
    assert len(results)==1
    result=results[0]
    assert not result['completed_required_duration']
    assert result['checkpoint_bytes']>0
    assert result['accepted_after_checkpoint_drain']<=5256
    assert result['transitions_per_s']>0
