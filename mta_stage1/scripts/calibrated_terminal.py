"""Explicit timetable-calibrated assumptions; never presented as NYCT limits."""
import copy
TERMINAL_CONNECTORS={'BMT-Q-Q11A_Q11B_s115::part0','BMT-Q-Q13B_Q13A_s115::part0',
    'BMT-Q-Q841A_Q841B_N138::part0','BMT-Q-Q843B_Q843A_N138::part0'}
MAIN={'BMT-Q-1::part0','BMT-Q-2::part0'}

def calibrate_paths(paths,settings):
    result=copy.deepcopy(paths);half=settings['train_length_m']/2
    for name,path in result.items():
        for phase in path['phases']:
            # Merge artificial speed-zone cuts, preserving the underlying route.
            raw=[]
            for s in phase['segments']:
                if raw and raw[-1]['part_id']==s['part_id'] and abs(raw[-1]['to_m']-s['from_m'])<1e-6 and (raw[-1]['to_m']-raw[-1]['from_m'])*(s['to_m']-s['from_m'])>0:
                    raw[-1]['to_m']=s['to_m'];raw[-1]['length_m']+=s['length_m']
                else:raw.append(dict(s))
            cursor=0.;zones=[];placed=[]
            for s in raw:
                end=cursor+s['length_m'];placed.append((cursor,end,s))
                if s['part_id'] not in MAIN:
                    crossing='_Q' in s['part_id'] or '-Q-Q' in s['part_id']
                    cap=settings['crossover_speed_mph']*.44704 if s['part_id'] in TERMINAL_CONNECTORS else 4.4704 if crossing else 5.
                    zones.append((cursor-half,end+half,cap,'crossover' if crossing else 'storage'))
                cursor=end
            segments=[]
            for start,end,s in placed:
                cuts=sorted({start,end}|{v for a,b,_,_ in zones for v in [a,b] if start<v<end})
                direction=1 if s['to_m']>s['from_m'] else -1
                for a,b in zip(cuts,cuts[1:]):
                    hit=[z for z in zones if z[0]<=(a+b)/2<=z[1]]
                    segments.append(dict(s,from_m=s['from_m']+direction*(a-start),to_m=s['from_m']+direction*(b-start),
                        length_m=b-a,speed_cap_m_s=min([20.]+[z[2] for z in hit]),speed_restriction_roles=sorted({z[3] for z in hit})))
            phase['segments']=segments
        if name.startswith(('8av_depart_','canarsie_depart_','east105_position_from_','park_')):
            path['phases'][0]['pause_before_s']=settings['terminal_preparation_s']
        path['calibration_status']='timetable_calibrated_research_assumption_not_verified_NYCT'
        path['calibration_settings']=copy.deepcopy(settings)
        path.pop('planning_seconds',None)
        path.pop('crossover_speed_m_s',None) # Actual limits are per segment.
    return result


def local_terminal_conflicts(groups,geometry,lengths,feet_to_m,clearance_m=10.):
    """Protect each junction and intersecting connector, not an entire ladder.

    Interval resources already include full train length and the safety margin.
    The additional 10 m around each measured contact is a research assumption.
    """
    result=copy.deepcopy(groups)
    for terminal in ['8av_throat','canarsie_throat']:
        original=result.pop(terminal);connectors=original['parts']
        for connector in connectors:
            line=geometry[connector]
            for lane in original['mainline_intervals_m']:
                main=geometry[lane]
                for side,point in [('start',line.interpolate(0)),('end',line.interpolate(line.length))]:
                    if point.distance(main)*feet_to_m>.25:continue
                    centre=main.project(point)*feet_to_m
                    result[f'{terminal}:{connector}:{lane}:{side}']=dict(parts=[connector],
                        mainline_intervals_m={lane:[max(0,centre-clearance_m),min(lengths[lane],centre+clearance_m)]})
        for i,a in enumerate(connectors):
            for b in connectors[i+1:]:
                if geometry[a].distance(geometry[b])*feet_to_m<=.25:
                    result[f'{terminal}:crossing:{a}:{b}']=dict(parts=[a,b],mainline_intervals_m={})
    return result
