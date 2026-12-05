"""Build explicit mainline paths under the approved physical-gap assumptions."""
import argparse
import hashlib
import json
from collections import defaultdict,Counter
from pathlib import Path

import pyarrow.parquet as pq
import shapely

from expanded_connectors import ContactGraph
from expanded_operating import load_profiles,vehicle_settings
from expanded_platforms import match_length,choose_length,fit_stop,name_key,PHYSICAL_CONFIG
from prescribed_routes import PrescribedRoutes
from review_expanded_tracks import matches

ROOT=Path(__file__).resolve().parents[1]


def build(variants,candidates,evidence,crosswalk,output):
    output.mkdir(parents=True,exist_ok=False)
    paths=pq.read_table(variants/'paths.parquet').to_pylist()
    parts={r['part_id']:r for r in pq.read_table(ROOT/'data/all_track_parts.parquet').to_pylist()}
    nearby=defaultdict(list);locations={}
    for row in pq.read_table(candidates).to_pylist():
        nearby[row['station_id']].append(row);locations[row['station_id'],row['part_id']]=row
    stops={r['stop_id']:r for r in pq.read_table(ROOT/'data/stops.parquet').to_pylist()}
    measurements=json.loads(evidence.read_text())
    for row in measurements:row['_name_key']=name_key(row['station_name'])
    chain_data=json.loads(crosswalk.read_text());chains=chain_data['station_chains'];source_names=defaultdict(set)
    for row in chain_data['evidence']:source_names[row['station_id'],row['physical_chain']].add(row['source_key'].split(':',2)[2])
    config=load_profiles();physical=json.loads(PHYSICAL_CONFIG.read_text())
    if physical['status']!='approved_research_assumptions':raise ValueError('Unapproved physical-gap rules')
    alias_file=ROOT/'configs/expanded_track_aliases.json'
    aliases={(r['service'],r['station_id'],r['source_track']):r['physical_route_id'] for r in json.loads(alias_file.read_text())['aliases']}
    observed=defaultdict(set);observed_any=defaultdict(set)
    for path in paths:
        if not path['matched_working_trips']:continue
        for row in path['platform_locations']:
            observed[path['service'],row['platform_id']].update(row['candidate_parts'])
            observed_any[row['platform_id']].update(row['candidate_parts'])
    templates={r['trip_id']:r['pattern_id'] for r in pq.read_table(ROOT/'data/trip_templates.parquet').to_pylist()}
    times=defaultdict(list);bounds={}
    for row in pq.read_table(ROOT/'data/stop_times.parquet').to_pylist():times[row['trip_id']].append(row)
    cap=next(r['value'] for r in config['operating'] if r['name']=='mainline_speed_cap')
    for trip,rows in times.items():
        rows.sort(key=lambda r:r['stop_sequence'])
        for a,b in zip(rows,rows[1:]):
            key=(templates[trip],a['stop_id'],b['stop_id'])
            bounds[key]=max(bounds.get(key,0),cap*(b['arrival_s']-a['departure_s']))
    graph=ContactGraph({k:shapely.from_wkb(v['wkb_native']) for k,v in parts.items()})
    planner=PrescribedRoutes(graph);point_cache={};measurement_checks={};unlocated_controls={}

    def platforms(service,platform,part_ids):
        result=[];vehicle=vehicle_settings(service,config);partial=config['partial_platforms'].get(platform[:-1])
        fraction=partial['open_front_cars']/vehicle['car_count'] if partial and partial['service']==service else 1.
        for part_id in sorted(part_ids):
            key=(service,platform,part_id)
            if key not in point_cache:
                candidates_for_part=[];part=parts[part_id];route=part['physical_route_id']
                match=match_length(stops[platform]['stop_name'],route,platform[-1],measurements)
                # Reuse the explicit station identity crosswalk before falling
                # back. Do not substitute a nearby station's measurements.
                if not match['candidate_lengths_m']:
                    recovered=[match_length(n,route,platform[-1],measurements)
                               for n in sorted(source_names[platform[:-1],route.rsplit('-',1)[0]])]
                    recovered=[r for r in recovered if r['candidate_lengths_m']]
                    if len(recovered)==1:match=recovered[0]
                selected=choose_length(match,route.split('-')[0],vehicle['length']*fraction-2*config['end_door_allowance']['value'],physical)
                measurement_checks['|'.join(key)]=dict(service=service,platform_id=platform,part_id=part_id,**selected)
                for sign in (-1,1):
                    fit=fit_stop(centre=locations[platform[:-1],part_id]['offset_along_geometry_m'],
                                 platform_length=selected['length_m'],part_length=part['length_m'],train_length=vehicle['length'],
                                 open_fraction=fraction,direction=sign,end_door_allowance=config['end_door_allowance']['value'])
                    if fit['centre_m'] is not None:
                        candidates_for_part.append(dict(platform_id=platform,part_id=part_id,centre_m=fit['centre_m'],direction=sign,
                            platform_length_m=selected['length_m'],length_basis=selected['length_basis'],
                            open_fraction=fraction,train_length_m=vehicle['length']))
                point_cache[key]=candidates_for_part
            result.extend(point_cache[key])
        return result

    def control(service,station,label):
        alias=aliases.get((service,station,label))
        options=[c for c in nearby[station] if (c['physical_route_id']==alias if alias else matches(label,c['physical_route_id'],service))]
        if len(options)>1 and station in chains and not alias:
            options=[c for c in options if c['physical_route_id'].rsplit('-',1)[0] in chains[station]]
        return [dict(part_id=c['part_id'],centre_m=c['offset_along_geometry_m'],direction=d,source_location=station,source_track=label)
                for c in options for d in (-1,1)]

    def unlocated_track(service,station,label):
        alias=aliases.get((service,station,label))
        allowed={k for k,p in parts.items() if (p['physical_route_id']==alias if alias else matches(label,p['physical_route_id'],service))}
        unlocated_controls['|'.join((service,station,label))]=dict(service=service,source_location=station,source_track=label,
            candidate_parts=sorted(allowed),basis='source_track_order_only',exact_location_known=False)
        return allowed

    grouped=defaultdict(list)
    for path in paths:grouped[path['pattern_id']].append(path)
    results=[]
    for number,(pattern_id,alternatives) in enumerate(sorted(grouped.items()),1):
        choices=[];failures=[]
        for path in alternatives:
            service=path['service'];layers=[];basis=[];control_layers=[[] for _ in path['platform_ids'][1:]]
            track_constraints=[[] for _ in control_layers]
            for row in path['platform_locations']:
                ids=set(row['candidate_parts'])
                source='whole_historical_variant'
                if not path['matched_working_trips']:
                    ids=observed[service,row['platform_id']] or observed_any[row['platform_id']]
                    source='approved_same_corridor_section_combination'
                layers.append(platforms(service,row['platform_id'],ids));basis.append(source)
            if path['historical_track_sequence']:
                indices={p[:-1]:i for i,p in enumerate(path['platform_ids'])};leg=None
                for row in path['historical_track_sequence']:
                    if row['location'] in indices:leg=indices[row['location']]
                    elif leg is not None and leg<len(control_layers):
                        if nearby[row['location']]:
                            points=control(service,row['location'],row['track'])
                            control_layers[leg].append(points)
                            track_constraints[leg].append({p['part_id'] for p in points})
                        else:
                            track_constraints[leg].append(unlocated_track(service,row['location'],row['track']))
            missing=[p for p,layer in zip(path['platform_ids'],layers) if not layer]
            if missing:
                failures.append(dict(variant_id=path['variant_id'],reason='unresolved_platform_track_or_fit',platforms=missing));continue
            if any(not c for leg in control_layers for c in leg):
                failures.append(dict(variant_id=path['variant_id'],reason='unresolved_historical_control_track'));continue
            limits=[bounds[pattern_id,a,b] for a,b in zip(path['platform_ids'],path['platform_ids'][1:])]
            chosen=planner.solve(layers,limits,control_layers,track_constraints=track_constraints)
            if chosen is None:
                failed_legs=[]
                for i,limit in enumerate(limits):
                    if planner.solve(layers[i:i+2],[limit],[control_layers[i]],track_constraints=[track_constraints[i]]) is None:
                        failed_legs.append(dict(from_platform=path['platform_ids'][i],to_platform=path['platform_ids'][i+1],
                            max_distance_m=limit,from_candidates=layers[i],to_candidates=layers[i+1],
                            controls=control_layers[i],track_constraints=[sorted(v) for v in track_constraints[i]],
                            path_without_controls=planner.solve(layers[i:i+2],[limit])))
                failures.append(dict(variant_id=path['variant_id'],reason='no_continuous_direction_preserving_path',failed_legs=failed_legs));continue
            choices.append(dict(chosen,variant_id=path['variant_id'],matched_working_trips=path['matched_working_trips'],
                                platform_basis=basis))
        result=dict(pattern_id=pattern_id,service=alternatives[0]['service'],platform_ids=alternatives[0]['platform_ids'],
                    resolved=bool(choices),failures=failures,physical_execution_verified=False)
        if choices:
            result['chosen']=min(choices,key=lambda r:(r['length_m'],r['variant_id']))
            result['feasible_variants']=len(choices)
        results.append(result)
        (output/(pattern_id+'.json')).write_text(json.dumps(result,indent=2))
        if number%20==0:print(json.dumps(dict(patterns=number,resolved=sum(r['resolved'] for r in results))),flush=True)
    (output/'measurement_recheck.json').write_text(json.dumps(measurement_checks,indent=2))
    (output/'unlocated_operating_points.json').write_text(json.dumps(unlocated_controls,indent=2))
    files=[variants/'paths.parquet',candidates,evidence,crosswalk,alias_file,PHYSICAL_CONFIG,
           ROOT/'configs/expanded_operating_assumptions.json',ROOT/'data/all_track_parts.parquet',ROOT/'data/stops.parquet',
           ROOT/'data/stop_times.parquet',ROOT/'data/trip_templates.parquet',Path(__file__),
           Path(__file__).with_name('prescribed_routes.py'),Path(__file__).with_name('expanded_platforms.py'),
           Path(__file__).with_name('expanded_connectors.py'),Path(__file__).with_name('review_expanded_tracks.py')]
    report=dict(patterns=len(results),resolved_patterns=sum(r['resolved'] for r in results),
                unresolved=[dict(pattern_id=r['pattern_id'],service=r['service'],failures=r['failures']) for r in results if not r['resolved']],
                measurement_basis_counts=dict(Counter(r['length_basis'] for r in measurement_checks.values())),
                source_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files},simulation_ready=False,
                remaining='Terminal/storage paths, finite initial parking, vehicle links and physical execution checks')
    (output/'coverage.json').write_text(json.dumps(report,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k not in ('source_sha256','unresolved')},indent=2))
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for field in ('variants','candidates','evidence','crosswalk','output-dir'):parser.add_argument('--'+field,type=Path,required=True)
    a=parser.parse_args();build(a.variants,a.candidates,a.evidence,a.crosswalk,a.output_dir)
