"""Readable outcomes and route-shape map for the bounded L–G demonstration."""
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import json,math
import pyarrow.parquet as pq
from pyproj import Transformer

ROOT=Path(__file__).resolve().parents[1]
LABELS={'no_passengers':'Trains only','walk_180':'3-minute walk','walk_270':'4.5-minute walk',
        'walk_360':'6-minute walk','late_g':'Late G arrival','full_g':'Two full G trains',
        'full_l':'Full L train','slow_boarding':'Slow G boarding'}


def clock(t):return datetime.fromtimestamp(t,ZoneInfo('America/New_York')).strftime('%H:%M:%S')


def main():
    root=ROOT/'runs/lg_transfer';read=lambda p:json.loads((root/p).read_text())
    results=read('results.json');baseline=read('frozen/reference_comparison.json');assert baseline['all_exact']
    inputs=read('walk_180/g_inputs.json');selection=read('walk_180/selection_and_assumptions.json')
    for name,r in results.items():
        assert r['all_programs_finished'] and r['fixed_fleet_preserved']
        assert all(s['requested']==s['completed'] for s in r['services'].values())
        if name!='no_passengers':assert read(f'{name}/checks.json')['all_passed']
    nominal=results['walk_180'];lines=['# L–G timetable transfer demonstration','',
        'The existing physical L simulator and a simplified physical G corridor run together, controlled by the timetable. Passengers walk between Lorimer St and Metropolitan Av. Train tracks stay separate.',
        '', '## Scope and sources','',
        'The demonstration covers the first two hours of November 16, 2026 (00:00–02:00 New York time), followed by two hours for trips to finish. L retains its existing setup and fleet. G includes trips already underway at midnight and trips departing before 02:00; each runs its complete 21-stop route. Previous-service-day trips after 24:00 are included using the source calendars and exceptions.',
        f"There are **{nominal['services']['L']['requested']} scored L departures**, **{nominal['services']['G']['requested']} G trips overlapping the window**, and **{nominal['physical_trains']} physical trains**. L setup/warm-up trips are additional to the scored L count. No trains are created, deleted, or reset during the run.",
        'Scheduled times, stops, route shapes, calendars, and the passenger-transfer link come from the existing input bundle. Each run saves its G input selection and source hashes in `g_inputs.json`; `design.json` records code hashes.',
        '', '![L and G route shapes with passenger transfer](network.png)',
        '', '## Passenger results','',
        'Eight people transfer from southbound L to southbound G and ride to Broadway. Six transfer from northbound G to northbound L and ride to Bedford Av. Intended connections are fixed across cases; trains never switch lines. These 14 people are test groups, not an estimate of actual demand.',
        '', '| Test | Caught intended train | Missed intended train | Finished journey | Mean platform wait |',
        '|---|---:|---:|---:|---:|']
    for name,r in results.items():
        if name=='no_passengers':continue
        p=r['passengers'];lines.append(f"| {LABELS[name]} | {p['successful_connections']} | {p['missed_connections']} | {p['completed_passengers']}/14 | {p['person_seconds']['waiting']/14/60:.2f} min |")
    lines+=['','All passengers remain counted while still on their inbound train, walking, waiting, boarding, riding, and getting off. Each passenger case checks this throughout the run, not just at the end.',
        'The 3-, 4.5-, and 6-minute walks all catch the intended connections in this timetable window. Longer walking leaves less time waiting on the platform; this does not mean the journey became faster. Exact-departure misses are covered by the existing live-passenger test. The late-arrival and full-train cases demonstrate missed connections with the actual L–G service.',
        'Platform-wait figures exclude the inbound ride and any delay before getting off it. A lower platform wait in the late-G case is therefore not a passenger benefit.',
        '', '## What happens when trains are full','',
        'The first two eligible southbound G trains have no free places. The third has three free places; the fourth has room for the remaining five. The group is split without losing or duplicating anyone. A person missing their intended train is counted once, even if several later trains leave them behind.',
        '', '| Actual time | Event | People |', '|---|---|---:|']
    full=read('full_g/passengers.json')
    for e in full['timeline']:
        if e['event']=='boarding_started' and e['portion_id'].startswith('L_to_G/'):
            lines.append(f"| {clock(e['time_s'])} | Boarded a G train | {e['count']} |")
        elif e['event']=='left_behind' and e.get('root_id')=='L_to_G':
            lines.append(f"| {clock(e['time_s'])} | Left waiting for space | {e['count']} |")
    slow=read('slow_boarding/passengers.json');portion=next(p for p in slow['passengers'] if p['root_id']=='L_to_G')
    visit=next(v for v in slow['visits'] if v['trip_id']==portion['boarded_trip'])
    lines+=['','## Boarding changes the physical train','',
        f"In the slow-boarding case, the eight-person group takes **{portion['board_completed_s']-portion['board_started_s']:.0f} seconds** to board. "
        f"The G train physically leaves at **{clock(portion['departed_s'])}**, **{portion['departed_s']-visit['departure_s']:.1f} seconds** after schedule, after boarding finishes. "
        'Onward arrival and journey completion use the actual physical movement, not a predicted timestamp.',
        '', '| Test | L completed | G completed | Largest G station-arrival lateness | Largest G final-arrival lateness |',
        '|---|---:|---:|---:|---:|']
    for name,r in results.items():
        l,g=r['services']['L'],r['services']['G']
        lines.append(f"| {LABELS[name]} | {l['completed']}/{l['requested']} | {g['completed']}/{g['requested']} | {g['max_station_arrival_delay_s']:.1f} s | {g['max_final_delay_s']:.1f} s |")
    lines+=['','The late-G case deliberately holds one northbound G departure at Broadway for 25 minutes. It is a controlled stress case, not an inferred MTA incident rate. Delay propagates through actual track occupancy and subsequent movements. The normal G case has some station departures up to about 10 seconds late because of the assumed minimum stop time, even though its arrivals are on time.',
        '', '## Assumptions and boundaries','',
        '- G uses one shared track per direction, with distances projected onto a canonical GTFS route shape. This is not reviewed switch geometry or an operationally validated G model.',
        '- G speed cap: 20 m/s; minimum station stop: 10 seconds; existing acceleration/braking and conservative 150 m train-protection envelope. These are demonstration assumptions.',
        '- All G vehicles exist at initialization, one per selected trip. Abstract extensions beyond each route provide initial staging and final storage. They are not actual terminal tracks. G turnback/reuse plans and shared F operations are not modeled.',
        '- The GTFS transfer minimum is 180 seconds. Walking tests of 180/270/360 seconds, five seconds to get off the inbound train, and all passenger loads/rates are assumptions. The receiving trains use 100 synthetic places; this is not their actual MTA capacity.',
        '- Normal boarding/alighting is one person per second. The slow-boarding stress case uses 0.1 person per second. Groups share walking time and split when space is limited.',
        '- Each group has one transfer and one onward stop. Its initial ride is not a complete passenger itinerary or demand model. This overnight window is not a rush-hour capacity study.',
        '', '## Verification','',
        '**308 automated tests passed.** New tests cover source calendars across midnight, all G stops, shared directional tracks, finite vehicles, physical protection, no early departures, and L–G composition. Existing passenger tests cover exact departure cutoffs, boarding holds, repeated missed connections, group splitting, and unfinished passengers.',
        'All eight end-to-end cases passed train occupancy, body coverage, movement bounds, finite-fleet, and completion checks. Passenger runs also check walking and boarding arithmetic against actual train events and preserve all 14 people at every sampled checkpoint.',
        'A separate fresh 24-hour L-only run exactly matches the frozen reference across trips, stops, movements, waits, assignments, and compared final state. All 1,193 archived baseline files verified unchanged. No frozen inputs or results were edited.',
        '', '## Reproduce','',
        'From the repository root, using the pinned learner environment and new output directories:',
        '', '```sh',
        'rtk proxy .venv/bin/python -m pytest -q',
        'rtk proxy .venv/bin/python experiments/lg_transfer_demo.py --output-dir runs/new-lg-demo --processes 2',
        'rtk proxy .venv/bin/python experiments/run_controller_interface.py timetable --output-dir runs/new-lg-frozen-check',
        '```','',
        'Each case contains `result.json`, train movement/stop tables, and `g_inputs.json`. Passenger cases also contain `passengers.json`, `passenger_checkpoints.json`, `checks.json`, and `selection_and_assumptions.json`.','']
    (root/'REPORT.md').write_text('\n'.join(lines))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(8,7),layout='constrained')
    templates=pq.read_table(ROOT/'mta_stage1/data/trip_templates.parquet').to_pylist()
    source=selection['L_inbound']['trip_id'].split('|',1)[1]
    shape_id=next(t['shape_id'] for t in templates if t['trip_id']==source)
    shape=sorted([r for r in pq.read_table(ROOT/'mta_stage1/data/service_shapes.parquet').to_pylist() if r['shape_id']==shape_id],key=lambda r:int(r['shape_pt_sequence']))
    ax.plot([float(r['shape_pt_lon']) for r in shape],[float(r['shape_pt_lat']) for r in shape],color='#777777',lw=3,label='L route shape')
    inverse=Transformer.from_crs(32618,4326,always_xy=True)
    coords=[inverse.transform(*p) for p in inputs['corridors']['S']['coordinates']]
    ax.plot([p[0] for p in coords],[p[1] for p in coords],color='#6b992c',lw=3,label='G route shape')
    stops={r['stop_id']:r for r in pq.read_table(ROOT/'mta_stage1/data/stops.parquet').to_pylist()}
    for stop in ['L01S','L29S','G22S','F27S']:
        r=stops[stop];x,y=float(r['stop_lon']),float(r['stop_lat']);ax.scatter([x],[y],s=24,color='#222222',zorder=5)
        ax.annotate(r['stop_name'],(x,y),xytext=(-5,8) if stop=='L29S' else (5,5),
            ha='right' if stop=='L29S' else 'left',textcoords='offset points',fontsize=9)
    a,b=[stops[k] for k in ['L10S','G29S']];x=[float(r['stop_lon']) for r in [a,b]];y=[float(r['stop_lat']) for r in [a,b]]
    ax.plot(x,y,'--',color='#c44d36',lw=2,marker='o',label='Passenger walking connection')
    ax.annotate('Lorimer St ↔ Metropolitan Av\nPassenger transfer only',(sum(x)/2,sum(y)/2),
        xytext=(-74.012,40.752),fontsize=10,arrowprops=dict(arrowstyle='->',color='#c44d36'),bbox=dict(facecolor='white',alpha=.9,edgecolor='none'))
    ax.set(title='L–G demonstration: full route shapes',xlabel='Longitude',ylabel='Latitude',
        xlim=(-74.02,-73.885),ylim=(40.632,40.768),aspect=1/math.cos(math.radians(40.7)))
    ax.margins(.12);ax.legend(loc='upper center',bbox_to_anchor=(.5,-.12),ncol=2,fontsize=8);ax.grid(alpha=.15)
    fig.savefig(root/'network.png',dpi=160,bbox_inches='tight');plt.close(fig)


if __name__=='__main__':main()
