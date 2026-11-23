"""Read-only verification of this frozen baseline using Python's standard library."""
from pathlib import Path
import hashlib,json,zipfile
root=Path(__file__).resolve().parent
record=json.loads((root/'freeze.json').read_text())
archive=root/record['archive']
assert archive.stat().st_size==record['archive_bytes'], 'Archive size changed'
assert hashlib.sha256(archive.read_bytes()).hexdigest()==record['archive_sha256'], 'Archive checksum changed'
with zipfile.ZipFile(archive) as z:
    manifest=json.loads(z.read('mta_stage1/data/bundle_manifest.json'))
    expected={'mta_stage1/'+r['path'] for r in manifest['files']}|{'mta_stage1/data/bundle_manifest.json'}
    assert set(z.namelist())==expected and len(z.namelist())==len(expected), 'Archive inventory changed'
    for row in manifest['files']:
        data=z.read('mta_stage1/'+row['path'])
        assert len(data)==row['bytes'] and hashlib.sha256(data).hexdigest()==row['sha256'], row['path']
    saved=json.loads(z.read('mta_stage1/calibration/validated_results.json'))
    assert saved==record['validated_results'], 'Sidecar results differ from archive'
    for name,run in saved['runs'].items():
        assert all(run['acceptance'].values()) and not run['input_hash_errors'], name
print(json.dumps(dict(baseline_id=record['baseline_id'],ok=True,files_verified=len(expected),sha256=record['archive_sha256']),indent=2))
