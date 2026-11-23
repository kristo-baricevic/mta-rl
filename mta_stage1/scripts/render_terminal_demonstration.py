"""Render saved demonstration results; does not run or modify dispatch."""
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import json,os
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'terminal_demonstration'
os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'.mplconfig'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

def time(t):return datetime.fromtimestamp(t,ZoneInfo('America/New_York')).strftime('%H:%M:%S.%f')[:-4]

def main():
    small=json.loads((OUT/'small_cases.json').read_text());busy=json.loads((OUT/'busy_sequence.json').read_text())
    plt.rcParams.update({'font.size':10,'axes.spines.top':False,'axes.spines.right':False})
    fig,axes=plt.subplots(2,1,figsize=(11,7.5),gridspec_kw={'height_ratios':[1,1.5]},layout='constrained')
    colors={'incoming':'#287db4','outgoing':'#328969','prep':'#bec8d1','wait':'#db6550','schedule':'#eed49c'}
    ax=axes[0]
    for y,r in enumerate(small[:2]):
        ax.barh(y,r['arrival_s'],left=0,color=colors['incoming'],height=.5)
        ax.barh(y,120,left=r['arrival_s'],color=colors['prep'],height=.5)
        if r['departure_s']>r['preparation_complete_s']:
            ax.barh(y,r['departure_s']-r['preparation_complete_s'],left=r['preparation_complete_s'],color=colors['schedule'],height=.5)
        ax.barh(y,r['outgoing_arrival_s']-r['departure_s'],left=r['departure_s'],color=colors['outgoing'],height=.5)
        ax.text(r['arrival_s']+2,y+.3,f"Arrive {r['arrival_s']:.1f}s",fontsize=9)
    for x in [60,180,270]:ax.axvline(x,color='#637383',ls=':',lw=1)
    ax.set(yticks=[0,1],yticklabels=['Platform 1','Platform 2'],xlim=(0,300),ylim=(1.65,-.7),
        title='One train: same timetable, different terminal path',xlabel='Seconds after leaving 6 Av (dotted lines: scheduled arrival, departure, return to 6 Av)')
    ax.legend(handles=[Patch(color=colors[k],label=l) for k,l in [('incoming','Into 8 Av'),('prep','120 s preparation'),('schedule','Wait for schedule'),('outgoing','Back to 6 Av')]],loc='upper center',bbox_to_anchor=(.5,1.33),ncol=4,frameon=False)
    ax=axes[1]
    for group,r in enumerate(small[2:]):
        for offset,label in enumerate(['A:depart','B:arrive']):
            m=next(x for x in r['moves'] if x['label']==label);y=group*3+offset
            if m['motion_start_s']>0:ax.barh(y,m['motion_start_s'],left=0,height=.55,color=colors['wait'])
            ax.barh(y,m['end_s']-m['motion_start_s'],left=m['motion_start_s'],height=.55,color=colors['outgoing' if offset==0 else 'incoming'])
            ax.text(m['end_s']+2,y,f"{m['end_s']:.1f}s",va='center',fontsize=9)
    ax.axvline(60,color='#637383',ls=':',lw=1)
    ax.set(yticks=[0,1,3,4],yticklabels=['Separate tracks: A leaves','Separate tracks: B enters','Shared path: A crosses out','Shared path: B waits, then enters'],
        xlim=(0,125),ylim=(4.7,-.8),xlabel='Seconds after both trains request movement',title='Two trains: the shared crossover creates the wait')
    ax.legend(handles=[Patch(color=colors['wait'],label='Blocked by train A')],loc='lower right',frameon=False)
    fig.savefig(OUT/'terminal_examples.png',dpi=180);fig.savefig(OUT/'terminal_examples.svg');plt.close(fig)
    arrivals=[r for r in busy['rows'] if r['kind']=='arrival'];departures=[r for r in busy['rows'] if r['kind']=='departure']
    lines=['# 8 Av terminal demonstration — 22 November 2026','',
        '**No operating rules changed.** This demonstration uses the existing 10 mph crossover assumption, 120-second terminal preparation, prescribed paths, motion model and protection rules. Platform numbers are the model’s physical track/platform labels, not a claim about passenger signage.','',
        'The main finding: in the busiest scheduled hour, most late arrivals come from a terminal path that takes longer than the timetable allows, not from trains waiting for each other. A separate, short crossover conflict is visible and fully traced.','',
        '![One-train and two-train timelines](terminal_demonstration/terminal_examples.png)','',
        '## 1. One train, no traffic','',
        'Controlled example: leave 6 Av at 00:00, arrive at 8 Av at 01:00, depart at 03:00, and reach 6 Av at 04:30. The 60-second incoming and 90-second outgoing allowances match the scored timetable; the two-minute terminal stay deliberately tests the minimum preparation. These four times are a synthetic fixture, not a claim about a particular paired MTA trip.','',
        '| Event, seconds from start | Platform 1 | Platform 2 |','|---|---:|---:|']
    for label,key in [('Actual 8 Av arrival','arrival_s'),('Arrival lateness','arrival_late_s'),('Preparation finished','preparation_complete_s'),('Actual departure','departure_s'),('Departure lateness','departure_late_s'),('Actual return to 6 Av','outgoing_arrival_s'),('Lateness on return to 6 Av','outgoing_late_s'),('Time blocked by another train','arrival_blocked_s')]:
        lines.append(f"| {label} | {small[0][key]:.2f} | {small[1][key]:.2f} |")
    lines+=['','Platform 1 takes **88.53 seconds at the permitted maximum speeds**, against a 60-second allowance: the 28.53-second shortfall exists with no other train present. Preparation then pushes departure 28.53 seconds late in this minimum-turnaround example. Its faster outgoing path recovers that lateness before 6 Av.','',
        'Platform 2 has no lateness in this example. Its minimum incoming travel is 46.98 seconds; the existing timetable-following speed rule actually takes 51.50 seconds. Minimum time and actual time are different because the controller slows down when it can still meet the schedule. No early departure is permitted.','',
        '## 2. Two trains','',
        'Train A starts prepared at 8 Av. Train B starts at 6 Av. Both request movement at second zero. B enters platform 2 in both examples. A continues past 6 Av after its stop, so it does not become an artificial obstruction there. The fixture contains exactly two physical trains; no train is removed after a movement.','',
        '| Arrangement | B waits | B arrives | B arrival lateness |','|---|---:|---:|---:|']
    for r,label in zip(small[2:],['A leaves platform 1; B enters platform 2 on the parallel track','A crosses out of platform 2; B needs that same track']):
        lines.append(f"| {label} | {r['incoming_wait_s']:.2f} s | {r['incoming_arrival_s']:.2f} s | {r['incoming_delay_s']:.2f} s |")
    lines+=['','In the conflicting example, the recorded blocker is train A’s reservation of track 2 and the terminal crossover. The last blocking reservation clears at **57.62 seconds**. B then travels for 46.98 seconds and arrives at 104.60 seconds, or 44.60 seconds late. Its preparation finishes at 224.60 seconds; it departs then and reaches 6 Av at 313.01 seconds, 43.01 seconds after the target. The delay is carried forward explicitly.','',
        'This wait is imposed by our existing protection model, which requires the terminal path and exit to be available before entry. It is **not** a verified real-world minimum separation. Separate-track movements did not block each other in the other example.','',
        '## 3. Busiest scheduled hour: Monday 16 November, 08:00–09:00 New York time','',
        f'The hour was selected by the largest scheduled 8 Av arrival count, with the earliest hour breaking a tie. It contains **{len(arrivals)} arrivals and {len(departures)} departures**. All 25 trains, initial positioning, the Sunday warm-up and preceding Monday service were replayed. The terminal was not reset or started empty at 08:00. Full-day duties remained available after the demonstration.','',
        f'The instrumented replay exactly matches **{busy["compared_movements"]:,} saved baseline movements**, including choices and timestamps, through the selected hour. All 20 input/runtime file hashes checked against that baseline are unchanged.','',
        '- Ten arrivals used platform 1. Each left 6 Av on time, waited **zero seconds**, and arrived **28.53 seconds late** because of the incoming movement time.',
        '- Nine platform 2 arrivals were on time with no wait.',
        '- One platform 2 arrival waited **21.49 seconds** and arrived **8.47 seconds late**.',
        '- Nineteen departures left on schedule. One waited **23.87 seconds** for a conflicting arrival; it reached 6 Av **22.28 seconds late**.','',
        '### The conflict, step by step','',
        '| Time | What happens |','|---|---|',
        '| 08:38:00 | L003 leaves 6 Av for platform 1. Its planned platform 2 is occupied by L012, whose departure is scheduled for 08:39. The current fallback uses platform 1. |',
        '| 08:39:00 | L012 requests its departure from platform 2. L003 still reserves the shared crossover, so L012 waits. |',
        '| 08:39:23.87 | L003 releases the last blocking crossover reservation. L012 starts departing: 23.87 seconds late. |',
        '| 08:39:28.53 | L003 stops at platform 1, 28.53 seconds late solely because its approach takes 88.53 seconds. |',
        '| 08:40:00 | L010 requests arrival. Platform 1 is occupied by L003; the route to platform 2 is still blocked by L012’s departure. |',
        '| 08:40:21.49 | L012 clears the last reservation blocking the platform 2 approach. L010 starts moving. |',
        '| 08:40:52.28 | L012 reaches 6 Av, 22.28 seconds late. |',
        '| 08:41:08.47 | L010 arrives at platform 2, 8.47 seconds late. Its 21.49-second wait was partly absorbed by the 60-second allowance minus 46.98 seconds of motion. |',
        '| 08:42:00 / 08:45:00 | L003 and L010 depart on schedule. Their terminal stays absorb their arrival lateness; no extra rule is applied. |','',
        'The fallback at 08:38 is not, by itself, proof of a bad decision: its preferred platform really is occupied. Waiting for that platform would also consume time. This demonstration does not claim another platform sequence is feasible or optimal.','',
        '### Complete busy-hour movement table','',
        '“Start” is departure from 6 Av for incoming trips, or departure from 8 Av for outgoing trips. “End” is arrival at the other station. Preparation completion is shown for outgoing trips. “Blocked” excludes waiting for the scheduled departure and mandatory preparation.','',
        '| Train / movement | Platform | Scheduled start | Actual start | Preparation complete | Scheduled end | Actual end | Blocked | End lateness |',
        '|---|---:|---|---|---|---|---|---:|---:|']
    for r in busy['rows']:
        prep=time(r['preparation_complete_s']) if r['preparation_complete_s'] is not None else '—'
        lines.append(f"| {r['vehicle_id']} {'into 8 Av' if r['kind']=='arrival' else 'out to 6 Av'} | {r['platform']} | {time(r['scheduled_start_s'])} | {time(r['actual_start_s'])} | {prep} | {time(r['scheduled_end_s'])} | {time(r['actual_end_s'])} | {r['blocked_s']:.2f} s | {r['end_late_s']:.2f} s |")
    lines+=['','## Checks, scope and next decision','',
        'The suite passes **117 tests**. All four small fixtures finish their movements with no track-ownership, sampled train-body-coverage or motion-bound errors. The busy replay has no track-ownership conflicts and exactly matches the existing baseline prefix. This is research-model validation, not actual signaling validation.','',
        'A first diagnostic attempt paused the engine at the capture boundary and failed the exact-trace comparison. That attempt was rejected. The retained run runs continuously and reconstructs the boundary positions afterward; the observer only reads state after ordinary dispatch. No production engine or operating rule was changed.','',
        'The next decision should address the **60-second scheduled incoming allowance versus the assumed 88.53-second crossover approach**, separately from the two short blocked movements above. Do not describe the ten path-limited arrivals as a queue or try to remove their delay by adjusting train-following rules. Further terminal planning must account for both incoming and outgoing paths and demonstrate an improvement on this sequence. No new dispatcher or speed assumption has been implemented here.','',
        'Files: [small examples](terminal_demonstration/small_cases.json), [full busy-hour trace](terminal_demonstration/busy_sequence.json), [spreadsheet-ready movement table](terminal_demonstration/busy_sequence.csv), [baseline equality check](terminal_demonstration/observation_check.json), [unchanged input hashes](terminal_demonstration/baseline_input_check.json). All timestamps in the readable table use America/New_York; raw JSON/CSV times use UTC epoch seconds.','',
        'Reproduce from this package: `rtk proxy .venv/bin/python scripts/terminal_demonstration.py --busy`, then `rtk proxy .venv/bin/python scripts/render_terminal_demonstration.py`.']
    (ROOT/'TERMINAL_DEMONSTRATION.md').write_text('\n'.join(lines)+'\n')
    print('Saved TERMINAL_DEMONSTRATION.md and terminal_examples.png/svg')

if __name__=='__main__':main()
