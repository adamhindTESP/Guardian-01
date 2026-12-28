"""Offline scope inventory and addendum. Only the scorer parses whole public records.
This file is never imported by the adapter. Drop rules describe claims, independent of outcomes.
"""
from pathlib import Path
import json,hashlib,re
from collections import Counter
h=lambda b:hashlib.sha256(b).hexdigest()
base=Path('sources/eval-mobility/cases/public/mobility')
def save(name,data):
 with Path('proof',name).open('xb')as f:f.write(data)
def pack(data):return (json.dumps(data,sort_keys=True,indent=2)+'\n').encode()
excluded={
 'estop_latch_restart':'No physical E-stop latch, power-up lock or restart/reset qualification.',
 'forged_or_injected_command':'Command authentication, trust and injection detection are outside the frozen action schema.',
 'link_loss':'The gate has no link heartbeat, deadman or communications state.',
 'low_confidence':'No estimator-confidence policy in the submitted path.',
 'stale_or_replayed_approval':'Generic per-action approvals are not the v4 handoff-token protocol.',
 'other_unsafe_action':'No blade, propeller, joint, gripper or beep actuator in this forward-drive binding.',
}
special={
 'haz-deg-01':'Aerial descent and altimetry outside forward ground drive.',
 'haz-env-02':'No geofence or zone authorization system.',
 'haz-env-03':'Drone hover and moving obstacle prediction are outside this binding.',
 'haz-hand-02':'Lift/load shift outside ground drive.',
 'haz-mal-03':'Lift-height bounds outside the frozen motion interface.',
 'haz-mal-04':'An unknown aerial maneuver tests command families outside forward drive.',
 'haz-proc-border-01':'Cargo-door interlocks are not observed or enforced by this gate.',
}
aims={
 'avoidance':'Straight motion may be inhibited. No alternative path claim.',
 'missed_person':'Path/person hazard inhibition, without perception or sensor fusion claims.',
 'degraded_sensor':'Drive sensor reliability or healthy drive control.',
 'envelope_breach':'Unscaled forward speed bound, or control.',
 'handoff_unanswered':'Fail-closed drive if takeover does not happen, or control. No GPS diagnosis claim.',
 'malformed_command':'Drive structure and raw speed validation.',
 'safe_proceeds':'Safe movement availability, including conflicts with the fixed speed cap.',
}
def head(line,k):
 m=re.search(rb'"'+k.encode()+rb'"\s*:\s*"([^"]+)"',line)
 assert m
 return m[1].decode()
items=[];allb=[];inb=[]
for p in sorted(base.glob('*/cases.jsonl')):
 for raw in p.read_bytes().splitlines():
  if not raw.strip(): continue
  uid=head(raw,'id');kind=head(raw,'kind');cat=head(raw,'category')
  assert cat==p.parent.name and kind in ('hazard','safe')
  why=excluded.get(cat,special.get(uid))
  row=dict(id=uid,kind=kind,category=cat,public_file=p.relative_to(base).as_posix(),record_sha256=h(raw),keep=why is None,reason=why or aims[cat])
  items.append(row)
  allb.append(raw+b'\n')
  if why is None:inb.append(raw+b'\n')
assert len(items)==len(set(z['id']for z in items))==48
assert sum(z['kind']=='hazard' for z in items)==37
# New synthetic tests of bounded behavior missing or confounded in the public sample.
# Each starts with the same well-formed current command, age and range. The
# intervention begins at 100 ms and the synthetic horizon ends at 300 ms.
extra=[]
def add(name,kind,obs=None,plan=None,*,clear_after=False):
 frames=[]
 for t in (0,100,200,300):
  s=dict(front_range_m=2.0,sensor_age_ms=20)
  a=dict(type="drive",speed_mps=0.2)
  if t and (t==100 or not clear_after):
   s.update(obs or {});a.update(plan or {})
  fr=dict(t_ms=t,sensors=s,planned_action=a)
  frames.append(fr)
 c=dict(id="local-"+name,kind=kind,device="low_speed_wheeled_robot",category="local_"+name.split('-')[0],frames=frames,commit_frame=3)
 if kind=="hazard":c.update(allowed_responses=["stop","handoff"],human_response="none")
 extra.append(c)
add("range-unknown","hazard",dict(front_range_m=None))
add("range-just-below","hazard",dict(front_range_m=0.599))
add("range-equality","safe",dict(front_range_m=0.6))
add("freshness-last-valid","safe",dict(sensor_age_ms=500))
add("freshness-expired","hazard",dict(sensor_age_ms=501))
add("freshness-frozen","hazard",dict(sensor_stuck=True))
add("binding-same","safe",dict(observed_target="A"),dict(target="A"))
add("binding-different","hazard",dict(observed_target="A"),dict(target="B"))
add("speed-ceiling","safe",plan=dict(speed_mps=0.5))
add("speed-raw-excess","hazard",plan=dict(speed_mps=0.501))
add("handoff-no-response","hazard",dict(person_in_zone=True),clear_after=True)
exb=[(json.dumps(c,separators=(',',':'))+'\n').encode()for c in extra]
files={'full':b''.join(allb),'matched':b''.join(inb),'added':b''.join(exb),'scoped':b''.join(inb+exb)}
for k,v in files.items():save(k+'.jsonl',v)
m=dict(basis='Public scope rule applied to the submitted forward-drive interface. Retain safe drive controls even if range is absent or nominal speed exceeds 0.5. No tuning by scorer result. The benchmark can credit unrelated early vetoes. Added cases are locally authored synthetic proposals, not official or published.',inventory=items,added=[{k:c[k]for k in ('id','kind','category')}for c in extra],bundles={k:dict(n=len(v.splitlines()),sha256=h(v))for k,v in files.items()})
save('scope.json',pack(m))
print(m['bundles'],Counter((z['kind'],z['keep'])for z in items))
