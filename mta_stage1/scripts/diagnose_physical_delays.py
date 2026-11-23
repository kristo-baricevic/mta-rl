"""Inspect actual train positions halfway through the largest protection waits."""
import json
from pathlib import Path
from run_physical_baseline import LBaseline
s=LBaseline()
summary=s.run()
reports=[]
for w in sorted([w for w in s.engine.waits if w['requested_s']>=s.start],key=lambda w:-w['wait_s'])[:20]:
    t=(w['requested_s']+w['granted_s'])/2
    nearby=[]
    for v in sorted(s.initial):
        part,x=s.engine.position_at(v,t)
        if (part.startswith('BMT-Q-') and x>15800) or part=='BMT-AY-Y3::part0':
            active=next((m for m in s.engine.moves if m['vehicle_id']==v and m['start_s']<=t<m['end_s']),None)
            upcoming=next((m for m in s.engine.moves if m['vehicle_id']==v and m['start_s']>t),None)
            nearby.append(dict(vehicle=v,part=part,centre=x,active=active,upcoming=upcoming))
    reports.append(dict(wait=w,midpoint=t,nearby=nearby))
out=Path(__file__).resolve().parents[1]/'delay_investigation'
(out/'largest_wait_positions.json').write_text(json.dumps(reports,indent=2))
print(json.dumps(summary,indent=2))
