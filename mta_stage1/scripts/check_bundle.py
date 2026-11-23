"""Verify the saved output manifest without rebuilding anything."""
from pathlib import Path
import hashlib,json,sys
ROOT=Path(__file__).resolve().parents[1]

def verify(root,manifest):
    errors=[]
    for r in manifest['files']:
        p=(root/r['path']).resolve()
        if not p.is_relative_to(root.resolve()):
            errors.append(f"Unsafe path: {r['path']}"); continue
        if not p.is_file(): errors.append(f"Missing: {r['path']}"); continue
        h=hashlib.sha256(p.read_bytes()).hexdigest()
        if h!=r['sha256'] or p.stat().st_size!=r['bytes']: errors.append(f"Changed: {r['path']}")
    return errors

if __name__=='__main__':
    manifest=json.loads((ROOT/'data/bundle_manifest.json').read_text())
    errors=verify(ROOT,manifest)
    print(json.dumps({'ok':not errors,'files_checked':len(manifest['files']),'errors':errors},indent=2))
    sys.exit(bool(errors))
