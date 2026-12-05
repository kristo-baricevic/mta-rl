"""Audit learned values against the maximum possible remaining stop reward."""
from pathlib import Path
import sys,json,argparse
import numpy as np
import torch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from apex_dqn import Learner

def diagnose(checkpoint,out,probe_checkpoint=None):
    model=Learner.load(checkpoint);rows=(Learner.load(probe_checkpoint) if probe_checkpoint else model).replay.rows
    x=np.stack([r.observation for r in rows])
    with torch.no_grad():q=model.online(torch.tensor(x)).numpy()
    legal=q.copy();legal[x[:,6]>0,:4]=-np.inf
    free=x[:,6]==0;stops=(legal.argmax(1)==0)&free
    probes=np.flatnonzero(stops&(x[:,5]==0))[:20]
    report=dict(checkpoint=str(checkpoint),probe_checkpoint=str(probe_checkpoint or checkpoint),examples=len(rows),updates=model.updates,
                zero_three_step_rewards=sum(r.reward==0 for r in rows),waiting_for_scheduled_departure=int((x[:,5]>0).sum()),
                values_above_remaining_stop_bound=int((legal.max(1)>x[:,3]*24+.001).sum()),
                greedy_stop_in_unlocked_states=int(stops.sum()),
                probes=[dict(encoded_observation=x[i].tolist(),q_values=q[i].tolist(),
                             remaining_stops=round(float(x[i,3]*24)),stop_advantage_over_max_speed=float(q[i,0]-q[i,4])) for i in probes])
    out.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items() if k!='probes'},indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('checkpoint',type=Path);p.add_argument('output',type=Path);p.add_argument('--probe-checkpoint',type=Path);a=p.parse_args();diagnose(a.checkpoint,a.output,a.probe_checkpoint)
