"""Additional recovery check: longer than the existing East 105 St queue.

No training or checkpoint selection. Preserve the original five-case results.
"""
from pathlib import Path
import argparse,json,multiprocessing
from concurrent.futures import ProcessPoolExecutor
from run_controlled_disruptions import evaluate_case,dump,digest


def run(root):
    complete=json.loads((root/'complete.json').read_text())
    checkpoint=root/'learner.pt';before=digest(checkpoint)
    orders=[('L012',-101,139)]
    manifest=root/'long_stop_manifest.json'
    if manifest.exists():raise FileExistsError(manifest)
    dump(manifest,dict(case='heldout_long_stop',orders_relative_to_101200=orders,
        duration_s=240,checkpoint_sha256=before,learning=False,
        reason='Primary short stops cleared before the existing queue; test recovery beyond that wait.',
        declared_after_primary_tests=True,keeps_all_primary_results=True))
    jobs=[('heldout_long_stop',orders,mode,checkpoint,root,complete['initial_state_sha256']) for mode in ('timetable','trained')]
    with ProcessPoolExecutor(max_workers=2,mp_context=multiprocessing.get_context('spawn')) as pool:
        rows=list(pool.map(evaluate_case,jobs))
    assert digest(checkpoint)==before
    dump(root/'long_stop_evaluation.json',rows)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('directory',type=Path)
    run(parser.parse_args().directory)
