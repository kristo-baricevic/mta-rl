"""Plot saved evidence without treating cumulative training counts as improvement."""
from pathlib import Path
import csv,json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter,MaxNLocator

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'runs/dqn_performance_summary'
OUT.mkdir(exist_ok=True)
def rows(name):
    with (ROOT/'runs'/name/'learning_curve.csv').open() as f:return list(csv.DictReader(f))

plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11,'axes.spines.top':False,
                     'axes.spines.right':False,'axes.titleweight':'bold','figure.facecolor':'#f7f9fc',
                     'axes.facecolor':'white','axes.labelcolor':'#283548','text.color':'#19273b'})
fig,axes=plt.subplots(1,2,figsize=(12,5.7))
fig.subplots_adjust(left=.08,right=.96,top=.77,bottom=.27,wspace=.28)
fig.suptitle('Single-worker DQN: first learning results',x=.08,y=.96,ha='left',fontsize=21,fontweight='bold')
fig.text(.08,.885,'The simple task was learned. L-line results establish working training, not better service.',fontsize=12)

for name,label,color,style,marker in [('dqn_toy_verified','Seed 7','#2463c5','-','o'),
                                       ('dqn_toy_seed11','Seed 11','#b9650b','--','s')]:
    data=rows(name)
    axes[0].plot([int(r['episode']) for r in data],[float(r['accuracy']) for r in data],
                 label=label,color=color,linestyle=style,marker=marker,markersize=4,linewidth=2,drawstyle='steps-post')
axes[0].set(title='Simple task: correct choices',xlabel='Training episodes',ylabel='Correct choices across two situations',ylim=(0,1.08),xlim=(0,510))
axes[0].yaxis.set_major_formatter(PercentFormatter(1));axes[0].set_yticks([0,.5,1])
axes[0].legend(loc='lower right',frameon=False)

data=rows('dqn_l_line_verified')
summary=json.loads((ROOT/'runs/dqn_l_line_verified/summary.json').read_text())
x=[0]+[int(r['updates']) for r in data]+[summary['updates']]
y=[0]+[int(r['completed_trips']) for r in data]+[summary['completed_learning_trips']]
axes[1].plot(x,y,color='#167e73',linewidth=2.5)
axes[1].scatter(x[-1],y[-1],color='#167e73',s=35)
axes[1].annotate('62 completed trips',(x[-1],y[-1]),xytext=(-12,-22),textcoords='offset points',ha='right',color='#126459',fontweight='bold')
axes[1].set(title='L line: training progress',xlabel='Learning updates',ylabel='Trips completed so far',ylim=(0,70))
axes[1].yaxis.set_major_locator(MaxNLocator(integer=True))
for ax in axes:ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
fig.text(.08,.135,'Simple task: wait at red, go at green. Both seeds finish at 2/2 correct choices.\nEach point evaluates these same two situations; this is a learning sanity check.',fontsize=9.5,linespacing=1.6)
fig.text(.55,.08,'10,495 examples; 2,607 updates; 13 trips still active.\nWarmup trips with exploration enabled.\nThese counts do not show better service.',fontsize=9.5,linespacing=1.6)
for suffix in ['png','svg']:fig.savefig(OUT/f'performance.{suffix}',dpi=180)
print(OUT/'performance.png')
