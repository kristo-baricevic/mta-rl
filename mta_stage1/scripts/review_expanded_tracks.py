"""Join dated NYCT track labels to nearby GIS tracks, retaining ambiguity.

Matching names and station proximity support a location crosswalk. They do not
establish a current switch permission, stopping position, or service path.
"""
import argparse,hashlib,json,re
from collections import defaultdict
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq


def matches(label,route,service):
    fields=route.split('-')
    if service in {'1','2','3','4','5','6','7'} and fields[0]!='IRT':return False
    if service not in {'1','2','3','4','5','6','7'} and fields[0]=='IRT':return False
    code=re.sub('[^A-Z0-9]','',label.upper())
    if code.isdigit():return fields[-1].isdigit() and int(code)==int(fields[-1])
    if fields[0]=='IRT' and code=='0M':return fields[-1]=='M'
    if re.fullmatch(r'[1-9][0-9]*[A-Z]',code):return fields[-1]==code
    return code==''.join(fields[1:]).upper()


def review(source_dirs,candidate_file,output):
    output.mkdir(parents=True,exist_ok=False)
    candidates=defaultdict(list)
    for r in pq.read_table(candidate_file).to_pylist():candidates[r['station_id']].append(r)
    rows=[];files=[candidate_file];shared=defaultdict(set)
    for folder in source_dirs:
        source=folder/'track_usage.json';files.append(source)
        provenance=json.loads((folder/'manifest.json').read_text())
        record=next(r for r in provenance if r['name']=='track_usage')
        if hashlib.sha256(source.read_bytes()).hexdigest()!=record['sha256']:raise ValueError('Source checksum differs')
        for r in json.loads(source.read_text()):
            if r.get('trip_type')!='0' or not r.get('track') or not r.get('direction'):continue
            station=r.get('gtfs_stop_id');service=r['line']
            found=[c for c in candidates.get(station,()) if matches(r['track'],c['physical_route_id'],service)]
            row=dict(service_date=record['service_date'],service=service,station_id=station,
                direction=r['direction'],source_track=r['track'],source_records=int(r['records']),
                candidate_parts=sorted(c['part_id'] for c in found),
                status='unique_historical_location_match' if len(found)==1 else 'ambiguous' if found else 'unmatched',
                approved_for_train_movement=False)
            rows.append(row)
            if len(found)==1:shared[station,found[0]['part_id']].add(service)
    pq.write_table(pa.Table.from_pylist(rows),output/'historical_track_crosswalk.parquet')
    report=dict(rows=len(rows),unique_location_matches=sum(r['status']=='unique_historical_location_match' for r in rows),
        ambiguous=sum(r['status']=='ambiguous' for r in rows),unmatched=sum(r['status']=='unmatched' for r in rows),
        shared_station_tracks=[dict(station_id=s,part_id=p,services=sorted(services))
            for (s,p),services in sorted(shared.items()) if len(services)>1],
        g_unresolved=[r for r in rows if r['service']=='G' and r['status']!='unique_historical_location_match'],
        source_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
        limitation='Historical track usage supports location review; current platform positions, paths and operating permissions remain separate checks')
    (output/'review.json').write_text(json.dumps(report,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k not in ('source_sha256','shared_station_tracks','g_unresolved')},indent=2))
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--sources',type=Path,nargs='+',required=True)
    parser.add_argument('--candidates',type=Path,required=True);parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args();review(args.sources,args.candidates,args.output_dir)
