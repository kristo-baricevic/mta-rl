"""Maps from the audited bundle: physical L geometry and separate passenger services."""
import os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'.mplconfig'))
import json
from collections import defaultdict
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator, FormatStrFormatter
import pyarrow.parquet as pq
import shapely
from pyproj import Transformer

DATA=ROOT/'data'; OUT=ROOT/'maps'; OUT.mkdir(exist_ok=True)
def rows(n): return pq.read_table(DATA/f'{n}.parquet').to_pylist()
def setup():
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'figure.facecolor':'#f6f7f9',
        'axes.facecolor':'#f6f7f9','text.color':'#172635','axes.labelcolor':'#506071','svg.fonttype':'none'})
def save(fig,name):
    fig.savefig(OUT/f'{name}.png',dpi=180,facecolor=fig.get_facecolor())
    fig.savefig(OUT/f'{name}.svg',facecolor=fig.get_facecolor())
    fig.savefig(OUT/f'{name}.pdf',facecolor=fig.get_facecolor())
    plt.close(fig)

def l_map():
    setup(); stations=rows('l_stations'); features=json.loads((DATA/'l_track_parts.geojson').read_text())['features']
    fig=plt.figure(figsize=(17,12))
    fig.text(.045,.955,'The L line and its passenger connections',fontsize=25,weight='bold')
    fig.text(.045,.922,'24 stations  •  18 connecting services  •  archived November 2026 schedule',fontsize=12,color='#506071')
    ax=fig.add_axes([.05,.10,.40,.77]); ax.set_xlim(0,1); ax.set_ylim(-1,24); ax.axis('off')
    ax.plot([.045,.045],[0,23],color='#92999f',lw=7,zorder=1)
    for i,s in enumerate(stations):
        y=23-i; connected=s['connecting_services']
        ax.scatter([.045],[y],s=90 if connected else 40,c='white',edgecolor='#172635',linewidth=1.5,zorder=3)
        ax.text(-.012,y,str(i+1),va='center',ha='right',fontsize=8,color='#506071')
        ax.text(.08,y,s['stop_name'],va='center',fontsize=10,weight='bold' if connected else 'normal')
        if connected:
            ax.text(.64,y,'  '.join(connected),va='center',fontsize=10,weight='bold',color='#066b85',
                    bbox=dict(boxstyle='round,pad=.35',fc='#e4f0f2',ec='none'))
    ax.text(.02,24,'STOPS & TRANSFERS',fontsize=10,weight='bold',color='#506071')
    # Geography from physical LRS tracks, not GTFS passenger shapes.
    geo=fig.add_axes([.50,.25,.46,.62])
    for f in features:
        rid=f['properties']['physical_route_id']; coords=f['geometry']['coordinates']
        x,y=zip(*[(p[0],p[1]) for p in coords])
        geo.plot(x,y,color='#374a5e' if rid in ['BMT-Q-1','BMT-Q-2'] else '#bd8156',lw=1.3 if rid in ['BMT-Q-1','BMT-Q-2'] else .8)
    for i,s in enumerate(stations):
        x,y=float(s['stop_lon']),float(s['stop_lat'])
        geo.scatter([x],[y],s=26,c='#f6f7f9',edgecolor='#066b85',zorder=3)
        geo.annotate(str(i+1),(x,y),xytext=(5,4),textcoords='offset points',fontsize=8,color='#066b85')
    geo.set_aspect(1/.758); geo.set_title('Physical track geometry · MTA LRS',loc='left',fontsize=13,weight='bold',pad=12)
    geo.set_xlabel('Longitude'); geo.set_ylabel('Latitude'); geo.grid(alpha=.12)
    for sp in geo.spines.values(): sp.set_visible(False)
    geo.legend(handles=[Line2D([0],[0],color='#374a5e',label='Main tracks'),Line2D([0],[0],color='#bd8156',label='Other track / yard candidates')],loc='lower left',frameon=False,fontsize=9)
    fig.text(.53,.13,'Numbers match the station list. Services vary by date and time;\nlabels include every saved schedule pattern (including Junius St).\nPassenger connections do not imply train movements.\nTrack connections and platform assignments still need review.',fontsize=10,linespacing=1.5,color='#506071')
    fig.text(.045,.045,'Sources: MTA regular GTFS (2026-10-28 feed); MTA DOS Track LRS (May 2026 asset).\nStation coordinates are GTFS station centres, not surveyed platform stopping points. Map is for research, not operations.',fontsize=9,color='#506071')
    save(fig,'l_line_and_transfers')

def expanded_map():
    setup(); routes=rows('routes'); patterns=rows('service_patterns'); shapes=defaultdict(list)
    for r in rows('service_shapes'): shapes[r['shape_id']].append(r)
    for k in shapes: shapes[k].sort(key=lambda r:int(r['shape_pt_sequence']))
    color={r['route_id']:'#'+r['route_color'] for r in routes}
    fig=plt.figure(figsize=(13,15)); ax=fig.add_axes([.05,.12,.72,.77])
    for p in sorted(patterns,key=lambda p:p['service']=='L'):
        pts=shapes[p['shape_id']]
        if not pts: continue
        ax.plot([float(r['shape_pt_lon']) for r in pts],[float(r['shape_pt_lat']) for r in pts],
            c='#343b42' if p['service']=='L' else color[p['source_route_id']],lw=2.7 if p['service']=='L' else .9,alpha=1 if p['service']=='L' else .48)
    for s in rows('l_stations'):
        ax.scatter([float(s['stop_lon'])],[float(s['stop_lat'])],s=20,c='white',edgecolor='#343b42',lw=.7,zorder=5)
    ax.set_aspect(1/.758); ax.axis('off')
    fig.text(.05,.95,'The transfer study: full service routes',fontsize=23,weight='bold')
    fig.text(.05,.923,'L plus its 18 directly connected services',fontsize=13,color='#506071')
    y=.85
    for label,c in [('L','#343b42'),('A  C  E','#0039a6'),('F  M','#ff6319'),('G','#6cbe45'),('J  Z','#996633'),('N  Q  R  W','#c99a00'),('1  2  3','#ee352e'),('4  5  6','#00933c')]:
        fig.text(.80,y,label,color=c,fontsize=15,weight='bold'); y-=.045
    fig.text(.80,.42,'Express F and 6\nfeed variants\nare included.',fontsize=10,linespacing=1.6,color='#506071')
    fig.text(.05,.075,'Passenger-service map, not a physical track graph. All saved route patterns are shown;\nbranches and services do not necessarily operate at the same time. Weekday, weekend\nand holiday availability are preserved in the input tables. No basemap is implied.',fontsize=11,linespacing=1.5,color='#506071')
    fig.text(.05,.025,'Source: archived MTA regular GTFS, 2026-10-28 feed. Full routes retained; physical paths still require review.',fontsize=9,color='#506071')
    save(fig,'expanded_service_routes')

def terminal_map():
    setup(); features=json.loads((DATA/'l_track_parts.geojson').read_text())['features']
    ll=Transformer.from_crs(2263,4326,always_xy=True)
    surrounding=[shapely.transform(shapely.force_2d(shapely.from_wkb(r['wkb_native'])),ll.transform,interleaved=False) for r in rows('all_track_parts')]
    fig,axes=plt.subplots(1,3,figsize=(18,7)); fig.subplots_adjust(left=.04,right=.97,bottom=.17,top=.8,wspace=.2)
    views=[('8 Av terminal',(-74.008,-73.998,40.7375,40.742)),('Broadway Junction / East New York',(-73.907,-73.899,40.672,40.681)),('Canarsie terminal / yard',(-73.907,-73.895,40.641,40.651))]
    for ax,(title,b) in zip(axes,views):
        box=shapely.box(b[0],b[2],b[1],b[3])
        for g in surrounding:
            if g.intersects(box): ax.plot(*g.xy,lw=.7,c='#c1c7cf',zorder=1)
        for f in features:
            xy=f['geometry']['coordinates']; rid=f['properties']['physical_route_id']
            ax.plot([p[0] for p in xy],[p[1] for p in xy],lw=1.2,c='#273b50' if rid in ['BMT-Q-1','BMT-Q-2'] else '#bb743d')
        ax.set_xlim(b[:2]); ax.set_ylim(b[2:]); ax.set_aspect(1/.758); ax.set_title(title,fontsize=12,weight='bold'); ax.tick_params(labelsize=8); ax.grid(alpha=.15)
        ax.xaxis.set_major_locator(MaxNLocator(3)); ax.xaxis.set_major_formatter(FormatStrFormatter('%.3f'))
    fig.text(.04,.92,'Track areas that need movement review',fontsize=23,weight='bold')
    fig.text(.04,.07,'Dark: L main tracks. Brown: L connector / yard candidates. Gray: other physical tracks, possibly at different levels.\nNearby endpoints are only candidates. Permitted direction, terminal reversal and shared resources remain unreviewed.',fontsize=11,color='#506071')
    save(fig,'terminal_review')

if __name__=='__main__':
    l_map(); expanded_map(); terminal_map()
    print(f'Created PNG, SVG and PDF maps in {OUT}')
