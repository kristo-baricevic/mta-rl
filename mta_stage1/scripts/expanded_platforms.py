"""Crosswalk saved platform lengths; keep approved gap assumptions explicit."""
import argparse,json,re,hashlib,math
from collections import Counter,defaultdict
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
from expanded_operating import vehicle_settings,load_profiles

# Reviewed name equivalents in the saved GTFS and station records. Scope each
# alias to its physical line: identical street names occur on different lines.
STATION_ALIASES={
    ('IRT','BB','Marble Hill-225 St'):'225th Street',
    ('IRT','BB','168 St-Washington Hts'):'168th Street',
    ('IRT','BB','116 St-Columbia University'):'116th Street',
    ('IRT','BB','Cathedral Pkwy (110 St)'):'110th Street',
    ('IRT','B','66 St-Lincoln Center'):'66th Street',
    ('IRT','V','Christopher St-Stonewall'):'Christopher Street',
    ('IRT','V','WTC Cortlandt'):'World Trade Center',
    ('IRT','F','Intervale Av'):'Intervale Ave-163rd Street',
    ('IRT','F','3 Av-149 St'):'3rd Ave -149th',
    ('IRT','F','149 St-Hostos'):'Grand Concourse (Mott) -149th',
    ('IRT','F','110 St-Malcolm X Plaza'):'110th Street',
    ('IRT','E','Atlantic Av-Barclays Ctr'):'Atlantic Ave',
    ('IRT','E','Eastern Pkwy-Brooklyn Museum'):'Brooklyn Museum',
    ('IRT','E','Franklin Av-Medgar Evers College'):'Franklin Ave',
    ('IRT','E','Crown Hts-Utica Av'):'Utica Ave',
    ('IRT','D','President St-Medgar Evers College'):'President Street',
    ('IRT','D','Newkirk Av-Little Haiti'):'Newkirk Ave',
    ('IRT','D','Flatbush Av-Brooklyn College'):'Flatbush Ave',
    ('IND','B','4 Av-9 St'):'4 Av',
    ('IRT','P','E 149 St'):'149th Street',
    ('IRT','MM','Brooklyn Bridge-City Hall'):'Brooklyn Bridge',
    ('IND','A','145 St'):'145th Street Upper',
    ('IND','A','W 4 St-Wash Sq'):'West 4th Street-Washington Square (Upper)',
    ('IND','B','W 4 St-Wash Sq'):'West 4th Street-Washington Square (Lower)',
    ('IND','A','High St'):'High Street-Brooklyn Bridge',
    ('IND','K','Ozone Park-Lefferts Blvd'):'Lefferts Blvd',
    ('IND','F','Howard Beach-JFK Airport'):'Howard Beach JFK',
    ('IND','F','Rockaway Park-Beach 116 St'):'Beack 116th Street Rockaway Park',
    ('IND','T','Lexington Av/63 St'):'63rd Street-Lexington',
    ('BMT','M','Myrtle-Wyckoff Avs'):'Wyckoff Ave',
    ('BMT','G','39 Av-Dutch Kills'):'39th Ave',
    ('BMT','G','Lexington Av/59 St'):'Lexington Ave',
    ('BMT','G','5 Av/59 St'):'5th Ave',
    ('BMT','A','8 St-NYU'):'8th Street',
    ('BMT','B','City Hall'):'City Hall Upper',
    ('BMT','B','Whitehall St-South Ferry'):'Whitehall Street',
    ('BMT','F','Atlantic Av-Barclays Ctr'):'Atlantic Ave (Pacific Street)',
    ('BMT','F','4 Av-9 St'):'9th Street',
    ('BMT','A','Atlantic Av-Barclays Ctr'):'Atlantic Ave',
    ('BMT','F','Bay Ridge-95 St'):'95th Street',
    ('IRT','J','138 St-Grand Concourse'):'138th Street',
    ('IRT','J','149 St-Hostos'):'149th Street',
    ('IRT','J','161 St-Yankee Stadium'):'161st Street',
    ('IRT','J','Bedford Park Blvd-Lehman College'):'Bedford Park Blvd',
    ('IRT','J','Mt Eden Av'):'Mount Eden Ave',
    ('IRT','MM','23 St-Baruch College'):'23rd Street',
    ('IRT','MM','Astor Pl'):'Astor Place',
    ('IRT','MM','Bleecker St'):'Bleeker Street-Broadway Lafayette',
    ('IRT','W','Nereid Av'):'Nereid Ave-238th Street',
    ('IRT','W','E 180 St'):'E 180th Street-Morris Park Ave',
    ('IRT','L','Grand Central-42 St'):'42nd Grand Central',
    ('IRT','P','St Lawrence Av'):'Saint Lawrence Ave',
    ('IRT','P','Westchester Sq-E Tremont Av'):'Westchester Square',
    ('IND','D','Forest Hills-71 Av'):'Forest Hills-71st Avenue',
    ('IND','D','Lexington Av/53 St'):'Lexington Avenue-53rd Street',
    ('IND','D','7 Av'):'7th Ave (Line D)',
    ('IND','A','Jay St-MetroTech'):'Jay Street-MetroTech (Inner)',
    ('BMT','J','Jamaica Center-York College'):'Jamaica Center-Parsons/Archer (Lower)',
}


def name_key(name):
    name=re.sub(r'\(([^)]*)\)',lambda m:m[1] if re.search(r'\d',m[1]) else '',name.lower())
    name=re.sub(r'(\d+)(st|nd|rd|th)\b',r'\1',name)
    for a,b in [('avenues','av'),('avenue','av'),('aves','av'),('ave','av'),('avs','av'),('streets','st'),('street','st'),('sts','st'),
        ('square','sq'),('parkway','pkwy'),('boulevard','blvd'),('road','rd'),('west','w'),('east','e'),
        ('north','n'),('south','s'),('heights','hts'),('turnpike','tpke'),('drive','dr'),('center','ctr'),
        ('highway','hwy'),('lane','ln'),('park','pk')]:
        name=re.sub(r'\b'+a+r'\b',b,name)
    return ''.join(sorted(re.findall(r'[a-z]+|[0-9]+',name)))


def match_length(name,physical_route,direction,records):
    division,chain,track=physical_route.split('-',2);matches=[];fallback=[];named=[]
    source_name=STATION_ALIASES.get((division,chain,name),name);name=name_key(source_name)
    for i,row in enumerate(records):
        if (row['division'],row['chain'])!=(division,chain):continue
        if (row['_name_key'] if '_name_key' in row else name_key(row['station_name']))!=name:continue
        p=row['platform'];tracks=set()
        for token in str(p.get('track','')).upper().replace(' ','').split('/'):
            # D1 and D-1 name track 1 on chain D. Preserve bare letter tracks
            # and reject other chain prefixes: B-1 must not become A-1.
            prefixed=re.fullmatch(r'([A-Z]+)-?(\d.*)',token)
            if prefixed:
                if prefixed[1]!=chain:continue
                token=prefixed[2]
            tracks.add(token)
        if p.get('station_wide') and type(p.get('len_ft')) in (int,float) and p['len_ft']>0:
            fallback.append((i,p['len_ft']*.3048));continue
        single=p.get('platform')=='1 of 1' and not p.get('track')
        directed=not p.get('track') and p.get('dir') in (direction,direction+'B')
        if type(p.get('len_ft')) not in (int,float) or p['len_ft']<=0:continue
        # A named physical track is stronger evidence than a service-wide
        # N/S label. Terminal arrivals and services that change local direction
        # can legitimately use a track whose source direction differs.
        if set(track.split('/'))<=tracks:
            named.append((i,p['len_ft']*.3048));continue
        if not single and not directed:continue
        if p.get('dir') and p['dir'] not in (direction,direction+'B'):continue
        matches.append((i,p['len_ft']*.3048))
    if named:matches=named
    used_fallback=not matches and bool(fallback)
    if used_fallback:matches=fallback
    values=sorted({v for _,v in matches})
    return dict(length_m=values[0] if len(values)==1 else None,source_indices=[i for i,_ in matches],
        source_station_name=source_name,
        candidate_lengths_m=values,station_level_approximation=used_fallback,status='matched_historical_length' if len(values)==1 else
        'conflicting_source_lengths' if values else 'missing_source_match')


def station_evidence(stations):
    """Keep explicit current/latest extension figures; never manufacture lengths."""
    rows=[]
    for i,station in enumerate(stations):
        if station.get('status','active')!='active':continue
        # Pick the latest evidence BEFORE filtering out absent lengths. Otherwise
        # an extension with only track-specific dimensions incorrectly revives
        # the original, shorter station-wide measurement.
        history=station.get('platform_history',[])
        current=[r for r in history if r.get('type')=='current']
        if current:chosen=current
        else:
            extensions=[r for r in history if r.get('type')=='extension' and type(r.get('year')) is int]
            if extensions:
                latest=max(r['year'] for r in extensions);chosen=[r for r in extensions if r['year']==latest]
            else:chosen=[r for r in history if r.get('type')=='original']
        for record in chosen:
            if type(record.get('length_ft')) not in (int,float) or record['length_ft']<=0:continue
            rows.append(dict(division=station['division'],chain=station['chain'],station_name=station['name'],
                platform=dict(len_ft=record['length_ft'],station_wide=True),source_station_index=i,
                source_history=record,status='historical_station_level_length_approximation'))
    return rows


PHYSICAL_CONFIG=Path(__file__).resolve().parents[1]/'configs/expanded_physical_assumptions.json'


def choose_length(match,division,door_span,physical_config=None,case='base'):
    config=physical_config or json.loads(PHYSICAL_CONFIG.read_text())
    if config.get('status')!='approved_research_assumptions':raise ValueError('Unapproved physical assumptions')
    if case not in ('low','base','high') or not math.isfinite(door_span) or door_span<=0:
        raise ValueError('Invalid platform length selection')
    values=match['candidate_lengths_m']
    if any(not math.isfinite(v) or v<=0 for v in values):raise ValueError('Invalid source platform length')
    result=dict(match,source_status=match['status'],source_candidate_lengths_m=list(values))
    if values and min(values)>=door_span:
        result.update(length_m=min(values),length_basis='reported_length' if len(set(values))==1 else 'shortest_reported_all_fit',
                      fallback_reason=None,length_low_m=min(values),length_high_m=max(values))
    else:
        fallback=config['platform_fallback_m'][division]
        result.update(length_m=fallback[case],length_basis='approved_nominal_fallback',
                      fallback_reason='reported_length_does_not_fit' if values else 'no_matching_measurement',
                      length_low_m=fallback['low'],length_high_m=fallback['high'])
    return result


def fit_stop(*,centre,platform_length,part_length,train_length,open_fraction,direction,end_door_allowance):
    if any(not math.isfinite(v) for v in (centre,platform_length,part_length,train_length,open_fraction,end_door_allowance)):
        raise ValueError('Finite platform settings required')
    if min(platform_length,part_length,train_length)<=0 or not 0<open_fraction<=1 or direction not in (-1,1) or end_door_allowance<0:
        raise ValueError('Invalid platform settings')
    span=train_length*open_fraction-2*end_door_allowance
    if span<=0:raise ValueError('Door allowance exceeds open-car length')
    status='matched_historical_length'
    if span>platform_length+1e-8:status='open_doors_exceed_platform'
    elif platform_length>part_length:status='platform_longer_than_geometry_part'
    platform_centre=min(max(centre,platform_length/2),part_length-platform_length/2)
    position=platform_centre-direction*train_length*(1-open_fraction)/2
    if position-train_length/2<0 or position+train_length/2>part_length:status='whole_train_exceeds_track_part'
    return dict(centre_m=position if status=='matched_historical_length' else None,
        platform_centre_m=platform_centre,train_length_m=train_length,door_span_m=span,
        rate_factor=open_fraction,status=status)


def build(platform_file,evidence_file,output,physical_file=None):
    root=Path(__file__).resolve().parents[1];platforms=pq.read_table(platform_file).to_pylist()
    evidence=json.loads(evidence_file.read_text());stops={r['stop_id']:r for r in pq.read_table(root/'data/stops.parquet').to_pylist()}
    for row in evidence:row['_name_key']=name_key(row['station_name'])
    config=load_profiles()
    physical_config=json.loads(physical_file.read_text()) if physical_file else None
    parts={r['part_id']:r for r in pq.read_table(root/'data/all_track_parts.parquet').to_pylist()}
    directions=defaultdict(set);path_file=platform_file.with_name('paths.parquet')
    for path in pq.read_table(path_file).to_pylist():
        locations=path['platform_locations']
        for a,b in zip(locations,locations[1:]):
            if not a['part_id'] or a['part_id']!=b['part_id']:continue
            delta=b['station_centre_offset_m']-a['station_centre_offset_m']
            if abs(delta)<1e-6:continue
            for location in (a,b):directions[path['service'],location['platform_id'],location['part_id']].add(1 if delta>0 else -1)
    rows=[]
    for row in platforms:
        if row['part_id'] is None:continue
        part=parts[row['part_id']];stop=row['platform_id'];name=stops[stop]['stop_name']
        match=match_length(name,part['physical_route_id'],stop[-1],evidence)
        vehicle=vehicle_settings(row['service'],config);train=vehicle['length'];length=match['length_m'];centre=row['station_centre_offset_m']
        partial=config['partial_platforms'].get(stop[:-1]);fraction=1.
        if partial and partial['service']==row['service']:fraction=partial['open_front_cars']/vehicle['car_count']
        if physical_config:
            match=choose_length(match,part['physical_route_id'].split('-')[0],
                train*fraction-2*config['end_door_allowance']['value'],physical_config)
            length=match['length_m']
        signs=directions[row['service'],stop,row['part_id']]
        fit=dict(centre_m=None,rate_factor=fraction,door_span_m=None,platform_centre_m=None)
        if length is not None:
            if fraction<1 and len(signs)!=1:match['status']='partial_platform_direction_requires_review'
            else:
                fit=fit_stop(centre=centre,platform_length=length,part_length=part['length_m'],train_length=train,
                    open_fraction=fraction,direction=next(iter(signs)) if len(signs)==1 else 1,
                    end_door_allowance=config['end_door_allowance']['value'])
                match['status']=fit.pop('status');fit.pop('train_length_m')
        ready=match['status']=='matched_historical_length'
        if ready and physical_config and match['length_basis']!='reported_length':
            match['status']='fits_declared_platform_assumption'
        rows.append(dict(service=row['service'],platform_id=stop,station_name=name,part_id=row['part_id'],
            **match,train_length_m=train,**fit,
            centre_shift_m=fit['centre_m']-row['station_centre_offset_m'] if ready else None,
            geometry_status='approved_approximate_center_rule' if ready else 'requires_review',
            operating_path_approved=False))
    output.mkdir(parents=True,exist_ok=False)
    pq.write_table(pa.Table.from_pylist(rows),output/'platforms.parquet',compression='zstd')
    report=dict(rows=len(rows),status_counts=dict(Counter(r['status'] for r in rows)),
        length_basis_counts=dict(Counter(r.get('length_basis','source_only') for r in rows)),
        g_unresolved=[r for r in rows if r['service']=='G' and r['centre_m'] is None],
        source_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (platform_file,path_file,evidence_file,
            root/'configs/expanded_operating_assumptions.json',root/'data/stops.parquet',root/'data/all_track_parts.parquet',Path(__file__),
            *([physical_file] if physical_file else []))},
        note='Vehicle center coordinates match physical engine semantics; front/rear are half a train length away. Source lengths remain historical approximations.')
    (output/'coverage.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--platforms',type=Path,required=True);p.add_argument('--evidence',type=Path,required=True)
    p.add_argument('--physical-assumptions',type=Path)
    p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.platforms,a.evidence,a.output_dir,a.physical_assumptions)
