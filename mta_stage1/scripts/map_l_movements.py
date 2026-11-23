"""Inspect prescribed research movements against the retained track geometry."""
from pathlib import Path
import os
ROOT=Path(__file__).resolve().parents[1]
os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'.mplconfig'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pyarrow.parquet as pq
import shapely
from shapely.ops import substring
FT=1200/3937

def build():
    parts={r['part_id']:shapely.force_2d(shapely.from_wkb(r['wkb_native'])) for r in pq.read_table(ROOT/'data/l_track_parts.parquet').to_pylist()}
    paths={r['movement_id']:r for r in pq.read_table(ROOT/'data/l_research_movements.parquet').to_pylist()}
    panels=[('8 Av: two departure berth options',['8av_depart_berth1','8av_depart_berth2']),
        ('Myrtle: enter middle track, then reverse',['myrtle_reverse']),
        ('Canarsie to East 105: empty positioning',['east105_position_from_berth1','east105_position_from_berth2']),
        ('Yard example: berth 1 to storage track 10',['park_10_from_berth1'])]
    fig,axes=plt.subplots(2,2,figsize=(13,11));colors=['#12689a','#d66a12','#258958','#9144a5']
    for ax,(title,names) in zip(axes.flat,panels):
        pieces=[]
        for name in names:
            for phase_index,phase in enumerate(paths[name]['phases']):
                gs=[substring(parts[s['part_id']],s['from_m']/FT,s['to_m']/FT) for s in phase['segments']]
                pieces.append((name,phase_index,gs))
        bounds=shapely.GeometryCollection([g for _,_,gs in pieces for g in gs]).bounds
        cx=(bounds[0]+bounds[2])/2;cy=(bounds[1]+bounds[3])/2
        for g in parts.values():
            x,y=g.xy;ax.plot([(v-cx)*FT for v in x],[(v-cy)*FT for v in y],color='#b8bdc3',lw=1,zorder=1)
        for i,(name,phase,gs) in enumerate(pieces):
            label=name.replace('8av_depart_','').replace('east105_position_from_','').replace('myrtle_reverse','Myrtle').replace('park_10_from_berth1','yard entry')
            label=label.replace('_',' ')+(f' — leg {phase+1}' if len(paths[name]['phases'])>1 else '')
            for j,g in enumerate(gs):
                x,y=g.xy;ax.plot([(v-cx)*FT for v in x],[(v-cy)*FT for v in y],color=colors[i],lw=2.3,label=label if j==0 else None,zorder=3)
            start=gs[0].coords[0];end=gs[-1].coords[-1]
            ax.scatter([(start[0]-cx)*FT],[(start[1]-cy)*FT],color=colors[i],marker='o',s=28,zorder=4)
            ax.scatter([(end[0]-cx)*FT],[(end[1]-cy)*FT],color=colors[i],marker='s',s=28,zorder=4)
        ax.set(xlim=((bounds[0]-cx)*FT-45,(bounds[2]-cx)*FT+45),ylim=((bounds[1]-cy)*FT-45,(bounds[3]-cy)*FT+45),
            title=title,xlabel='East/west distance (m)',ylabel='North/south distance (m)',aspect='equal')
        ax.grid(alpha=.15);ax.legend(fontsize=8,loc='best')
    fig.suptitle('L operating paths proposed for the research simulator',fontsize=17)
    fig.text(.5,.025,'Circles: leg starts. Squares: leg ends. Reversal occurs at the shared endpoint between legs.\nTrack geometry is sourced; movement permissions, stopping positions and operating limits are research assumptions.',ha='center',fontsize=10)
    fig.tight_layout(rect=(0,.065,1,.96))
    for ext in ['png','svg']:fig.savefig(ROOT/f'maps/l_operating_movements.{ext}',dpi=160)
    plt.close(fig)

if __name__=='__main__':build()
