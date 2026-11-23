"""Show station outlines against track geometry; never imply surveyed platform edges."""
import os,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'.mplconfig'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pyarrow.parquet as pq
from shapely.geometry import shape
import shapely
from pyproj import Transformer

def build():
    xy=Transformer.from_crs(4326,2263,always_xy=True)
    stations={s['gtfs_stop_id']:s for s in pq.read_table(ROOT/'data/l_station_complex_crosswalk.parquet').to_pylist()}
    polygons=json.loads((ROOT/'data/l_station_envelopes.geojson').read_text())['features']
    tracks=pq.read_table(ROOT/'data/l_track_parts.parquet').to_pylist()
    fig,axes=plt.subplots(2,2,figsize=(12,9))
    for ax,sid in zip(axes.flat,['L01','L02','L22','L29']):
        s=stations[sid]; cx,cy=xy.transform(float(s['gtfs_longitude']),float(s['gtfs_latitude']))
        for f in polygons:
            g=shapely.transform(shape(f['geometry']),xy.transform,interleaved=False)
            for poly in (g.geoms if g.geom_type=='MultiPolygon' else [g]):
                x,y=poly.exterior.xy
                ax.fill([(v-cx)*.3048006096 for v in x],[(v-cy)*.3048006096 for v in y],color='#f2b94b',alpha=.32)
        for r in tracks:
            g=shapely.force_2d(shapely.from_wkb(r['wkb_native']))
            x,y=g.xy; ax.plot([(v-cx)*.3048006096 for v in x],[(v-cy)*.3048006096 for v in y],color='#275d87',lw=1)
        ax.scatter([0],[0],color='black',s=30,zorder=5)
        ax.set(xlim=(-240,240),ylim=(-180,180),aspect='equal',title=s['stop_name'],xlabel='East/west distance (m)',ylabel='North/south distance (m)')
        ax.grid(alpha=.15)
    fig.suptitle('L station outlines and track geometry',fontsize=18)
    fig.text(.5,.025,'Gold: MTA station outline  •  Blue: saved track geometry  •  Black: station centre\nOutlines can overlap across floors. These are not surveyed platform edges or approved train paths.',ha='center',fontsize=10)
    fig.tight_layout(rect=(0,.075,1,.95))
    for ext in ['png','pdf','svg']: fig.savefig(ROOT/f'maps/platform_evidence.{ext}',dpi=160)
    plt.close(fig)

if __name__=='__main__': build()
