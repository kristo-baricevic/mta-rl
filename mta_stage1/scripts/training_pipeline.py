"""One manifest-driven APEX training entry point for both Part 2 rewards.

Development validation is explicitly distinct from the seven-/28-day study.
Final-study input gates prevent a short L–G demonstration being relabeled final.
"""
from pathlib import Path
from datetime import date
import hashlib,json,time
from apex_dqn import Config,Learner,observation_spec
from parallel_collection import AsyncTrainer


def validate_manifest(manifest):
    if manifest['purpose'] not in ('development','final'):raise ValueError('Declare development or final purpose')
    if type(manifest['training_budget']) is not int or manifest['training_budget']<=5000:raise ValueError('Budget must exceed initial collection')
    if manifest['workers'] not in (1,2,4):raise ValueError('Worker count must be measured at 1, 2 or 4')
    ids=[];scenarios=[];stream_partitions={}
    for partition in ('training','validation','testing'):
        rows=manifest[partition]
        if not rows:raise ValueError('Each partition requires declared scenarios')
        ids.extend(r['id'] for r in rows);scenarios.extend(rows)
        if any(r['spec'].get('observation_version')!='plan_v1' for r in rows):raise ValueError('Plan action/observation schema required')
        for row in rows:
            for stream in row.get('random_streams',[]):
                key=json.dumps(stream,sort_keys=True)
                if key in stream_partitions and stream_partitions[key]!=partition:
                    raise ValueError('Random scenario streams overlap across partitions')
                stream_partitions[key]=partition
            spec=row['spec']
            if 'service_date' in row and spec.get('service_date')!=row['service_date']:
                raise ValueError('Declared date differs from the executed scenario')
            if 'service_hours' in row and spec.get('hours')!=row['service_hours']:
                raise ValueError('Declared duration differs from the executed scenario')
            if 'finish_hours' in row and row['finish_hours']!=2:
                raise ValueError('Simulator requires the planned two-hour finish')
    if len(ids)!=len(set(ids)):raise ValueError('Scenario partitions overlap')
    if manifest['purpose']=='final':
        if any(r['spec']['kind'] in ('mini','lg') for r in scenarios):
            raise ValueError('Demonstration inputs do not satisfy final-study geometry/fleet/calendar requirements')
        if {r['horizon_days'] for r in manifest['testing']}!={7,28}:raise ValueError('Both seven- and 28-day studies required')
        if {date.fromisoformat(r['service_date']).weekday() for r in manifest['training']}!=set(range(7)):
            raise ValueError('Training must cover all seven calendar day types')
        if any(r['service_hours']!=24 or r['finish_hours']!=2 for r in manifest['training']):raise ValueError('Full-day training plus two-hour finish required')
        raise ValueError('Final-study validation is not complete: validated expanded inputs, warm-up sensitivity and compute freeze are still required')
    return manifest


def run_training(manifest,output_dir,*,reward_mode):
    """Same scenarios, architecture, allowance and collector for either reward."""
    validate_manifest(manifest)
    if reward_mode not in ('stop','transfer','local_stop','local_transfer'):raise ValueError('Unknown comparison reward')
    out=Path(output_dir);out.mkdir(parents=True,exist_ok=False)
    encoded=json.dumps(manifest,sort_keys=True,allow_nan=False).encode();identity=hashlib.sha256(encoded).hexdigest()
    config=Config.planned(manifest['seed']);learner=Learner(config)
    spec=dict(kind='scenario_set',scenarios=[r['spec'] for r in manifest['training']],
        reward_mode=reward_mode,observation_version='plan_v1',planned_training=True,training_budget=manifest['training_budget'])
    record=dict(manifest=manifest,manifest_sha256=identity,reward_mode=reward_mode,
        observation_schema=observation_spec('plan_v1')[2],status='running',
        code_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(__file__).parent.glob('*.py')})
    (out/'manifest.json').write_text(json.dumps(record,indent=2))
    started=time.monotonic()
    try:
        with AsyncTrainer(learner,workers=manifest['workers'],spec=spec,batch_size=256,seed=manifest['seed']+10000) as trainer:
            trainer.run_to(manifest['training_budget'])
            trainer.save(out/'checkpoint',identity)
            record.update(status='completed',accepted_transitions=trainer.accepted,updates=learner.updates,
                expected_updates=(trainer.accepted-5000)//256,wall_seconds=time.monotonic()-started,
                max_policy_lag=trainer.max_policy_lag)
            if record['updates']!=record['expected_updates']:raise RuntimeError('Learning update allowance not completed')
    except BaseException as error:
        record.update(status='failed',error=str(error));(out/'manifest.json').write_text(json.dumps(record,indent=2));raise
    (out/'manifest.json').write_text(json.dumps(record,indent=2))
    return record


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--reward-mode',choices=('stop','transfer'),required=True)
    args=parser.parse_args()
    print(json.dumps(run_training(json.loads(args.manifest.read_text()),args.output_dir,reward_mode=args.reward_mode),indent=2))
