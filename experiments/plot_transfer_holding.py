"""Plot saved transfer-holding comparisons; does not train or modify agents."""
import argparse
import csv
import json
import os
import tempfile
from pathlib import Path
os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "mta-rl-matplotlib"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from transfer_holding import Scenario, TransferEnvironment, run_episode

LABELS = {"baseline":"Existing controller", "sarsa":"Sarsa", "q_learning":"Q-learning", "monte_carlo":"Monte Carlo"}
COLORS = {"baseline":"#606873", "sarsa":"#177dba", "q_learning":"#dd8030", "monte_carlo":"#39945c"}
METRICS = [("total_person_seconds", "Total passenger time (minutes)", 1/60),
           ("missed_connections", "Passengers missing their connection", 1),
           ("train_delay_seconds", "Connecting train delay (seconds)", 1),
           ("onboard_delay_person_seconds", "Delay to existing riders (passenger-minutes)", 1/60)]

def read(path):
    with path.open() as f:
        return [{k: v if k=="method" else float(v) for k,v in row.items()} for row in csv.DictReader(f)]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    args=parser.parse_args(); out=args.run_dir
    settings=json.loads((out/"settings.json").read_text())
    final=read(out/"final_evaluation.csv"); learning=read(out/"learning.csv")
    methods = [m for m in LABELS if any(r["method"] == m for r in final)]
    env=TransferEnvironment()
    baseline=[run_episode(env,None,Scenario(**case)) for case in settings["development_cases"]]
    (out/"development_baseline.json").write_text(json.dumps(baseline,indent=2))
    plt.rcParams.update({"font.size":10,"axes.spines.top":False,"axes.spines.right":False})
    fig,axes=plt.subplots(2,2,figsize=(12,8),layout="constrained")
    for ax,(key,title,scale) in zip(axes.flat,METRICS):
        ax.axhline(np.mean([v[key] for v in baseline])*scale,color=COLORS["baseline"],ls="--",label=LABELS["baseline"])
        for method in [m for m in methods if m != "baseline"]:
            rows=[r for r in learning if r["method"]==method]
            episodes=sorted({r["episode"] for r in rows})
            values=np.array([[r[key]*scale for r in rows if r["episode"]==e] for e in episodes])
            mean=values.mean(axis=1); se=values.std(axis=1,ddof=1)/np.sqrt(values.shape[1]) if values.shape[1]>1 else np.zeros(len(mean))
            ax.plot(episodes,mean,color=COLORS[method],label=LABELS[method])
            ax.fill_between(episodes,mean-se,mean+se,color=COLORS[method],alpha=.15)
        ax.set(xlabel="Training episodes",ylabel=title);ax.grid(alpha=.2);ax.legend(fontsize=8)
    fig.suptitle("Transfer holding: learning progress\nGreedy evaluations on the same 20 development cases; shading = one SE across training seeds",fontsize=12)
    for ext in ("png","pdf"): fig.savefig(out/f"learning_curves.{ext}",dpi=180)
    plt.close(fig)
    fig,axes=plt.subplots(2,2,figsize=(12,8),layout="constrained")
    summary={}
    for ax,(key,title,scale) in zip(axes.flat,METRICS):
        for x,method in enumerate(methods):
            rows=[r for r in final if r["method"]==method]
            seeds=sorted({r["seed"] for r in rows})
            means=np.array([np.mean([r[key]*scale for r in rows if r["seed"]==s]) for s in seeds])
            ax.bar(x,means.mean(),color=COLORS[method],alpha=.85)
            if len(means)>1:
                ax.scatter(np.linspace(x-.08,x+.08,len(means)),means,color="black",s=22,zorder=3)
            summary.setdefault(method,{})[key]=float(means.mean()/scale)
        ax.set_xticks(range(len(methods)),[LABELS[m] for m in methods]);ax.set_ylabel(title);ax.grid(axis="y",alpha=.2)
    fig.suptitle("Final comparison: 100 matched test scenarios\nBars = mean; dots = each trained seed's mean. Lower is better on these four measures.",fontsize=12)
    for ext in ("png","pdf"): fig.savefig(out/f"final_comparison.{ext}",dpi=180)
    plt.close(fig)
    print(json.dumps(summary,indent=2))

if __name__=="__main__": main()
