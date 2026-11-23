"""Package derived research inputs; retain raw sources locally, outside compact ZIP."""
from pathlib import Path
import hashlib,json,zipfile
ROOT=Path(__file__).resolve().parents[1]
EXCLUDED={'.venv','.mplconfig','.pytest_cache','__pycache__','sources_20261121'}

def files():
    return sorted(p for p in ROOT.rglob('*') if p.is_file() and not EXCLUDED.intersection(p.relative_to(ROOT).parts) and p.suffix!='.pyc' and p!=ROOT/'data/bundle_manifest.json')

if __name__=='__main__':
    records=[dict(path=str(p.relative_to(ROOT)),bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in files()]
    manifest=ROOT/'data/bundle_manifest.json'
    manifest.write_text(json.dumps(dict(files=records,note='Derived local research package. Raw sources excluded; see supplemental source manifest and local sources_20261121 directory. Manifest does not hash itself.'),indent=2)+'\n')
    target=ROOT.parent/'MTA_Stage1_Inputs_and_Maps.zip'
    with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in files()+[manifest]: z.write(p,arcname='mta_stage1/'+str(p.relative_to(ROOT)))
    print(json.dumps(dict(path=str(target),bytes=target.stat().st_size,files=len(records)+1)))
