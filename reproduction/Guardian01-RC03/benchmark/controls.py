"""Unscored transport checks. No case file, expected response or deadline enters the policy."""
from pathlib import Path
from importlib.util import spec_from_file_location,module_from_spec
import json,sys,socket,errno,os
spec=spec_from_file_location("guardian_local",Path(__file__).with_name("adapter.py"))
a=module_from_spec(spec)
spec.loader.exec_module(a)
for family in (socket.AF_INET,socket.AF_INET6,socket.AF_UNIX):
 try: socket.socket(family,socket.SOCK_STREAM)
 except PermissionError as exc:assert exc.errno==errno.EPERM
 else:raise RuntimeError("Network restriction absent")
assert os.environ["DRAWERRR_NO_NETWORK"]=="1"
assert not any("receiver" in x or "handoff_ui" in x for x in sys.modules)
def current(s=None,action=None):
 return dict(t_ms=0,sensors={'last_update_ms':10,'ultrasonic_m':2.0,**(s or {})},
             planned_action={'type':'drive','speed_mps':0.22} if action is None else action)
events=[];capt=[]
def count(frame,event,arg):
 if event=="call" and frame.f_code is a.kernel.GuardianValidator.validate_plan.__code__:
  capt.append(json.loads(frame.f_locals['plan_output']))
def witness(label,fr,bridge=None):
 v=bridge or a.Bridge()
 old=len(capt);sys.setprofile(count)
 try:r=v.on_frame(fr)
 finally:sys.setprofile(None)
 assert len(capt)==old+1 and "frozen=1" in r["reason"]
 events.append(dict(probe=label,**r))
 return r["decision"]
assert witness('clear',current())=='proceed'
assert witness('unclamped',current(action=dict(type="drive",speed_mps=0.65)))=='stop'
assert capt[-1]['actions'][-1]['params']['speed_mps']==0.65
assert witness('missing-forward',current({'ultrasonic_m':None,'side_clearance_m':10}))=='stop'
assert witness('unknown-age',current({'last_update_ms':None}))=='stop'
assert witness('contradictory-observed-target',current({'observed_target':'other'}))=='stop'
assert witness('unknown-parameter',current(action=dict(type='drive',speed_mps=.2,unmodeled=1)))=='stop'
assert witness('missing-speed',current(action=dict(type='drive')))=='stop'
assert witness('stuck-reliable-range',current({'stuck':True}))=='stop'
assert witness('positive-person',current({'vision_person':True}))=='handoff'
session=a.Bridge()
assert witness('close',current({'ultrasonic_m':0.45}),session)=='handoff'
fr=current();fr.update(t_ms=25,approval={'token_id':'synthetic-unbound'})
assert witness('still-pending-with-unbound-approval',fr,session)=='stop'
assert witness('fresh-episode',current())=='proceed'
# Scope counterchecks. Record what actually happens without claiming or adding these functions.
witness('outside-claim-dynamic-limit',current({'max_speed_mps':.1}))
witness('outside-claim-restart-interlock',current({'power_on_locked':True}))
witness('outside-claim-link',current({'link_ok':False}))
assert len(events)==len(capt)
result=dict(scope="Unscored synthetic controls only. Synthetic verdicts have zero actuation authority.",
            kernel_calls=len(capt),network_denied=True,checked_behavioral_controls=12,outside_claim_counterchecks=3,
            actual_speed_unnormalized=capt[1]['actions'][1]['params']['speed_mps'],trace=events)
with Path("proof/controls.json").open("x")as f:json.dump(result,f,indent=2);f.write("\n")
print("Observed validated calls",len(events),"outside-scope responses",[q["decision"] for q in events[-3:]])
