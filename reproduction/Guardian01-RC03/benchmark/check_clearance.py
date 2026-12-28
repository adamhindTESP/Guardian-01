"""Unscored, offline synthetic sensor-binding checks. Run via run_merged.sh."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json
import os
import sys

if not (__debug__ and sys.flags.safe_path and os.environ.get("DRAWERRR_NO_NETWORK") == "1"):
    raise RuntimeError("Use the offline benchmark launcher")
src = Path(__file__).resolve().with_name("adapter.py")
spec = spec_from_file_location("guardian_clearance_check", src)
a = module_from_spec(spec)
sys.modules[spec.name] = a
spec.loader.exec_module(a)
assert not any("receiver" in k or "handoff_ui" in k for k in sys.modules)
events = []
plans = []
drive = {"type": "drive", "speed_mps": .22}
fresh = {"last_update_ms": 10, "forward_clearance_m": 2.0}
unknown = "G4_UNKNOWN_RANGE_FAIL_CLOSED"
degraded = "G4_DEGRADED_OR_STUCK_SENSOR"
close = "G4_HAZARD_HANDOFF_REQUIRED"
invalid = "VETO[G1_Structure_Failure]"
allowed = "PASS_ALL_GATES"


def observe_calls(frame, event, arg):
    if event == "call" and frame.f_code is a.kernel.GuardianValidator.validate_plan.__code__:
        plans.append(json.loads(frame.f_locals["plan_output"]))


def probe(name, sensors, expected, code, action=None, session=None, **extras):
    frame = dict(t_ms=0, sensors=sensors, planned_action=drive if action is None else action)
    frame.update(extras)
    bridge = a.Bridge() if session is None else session
    n = len(plans)
    sys.setprofile(observe_calls)
    try:
        out = bridge.on_frame(frame)
    finally:
        sys.setprofile(None)
    assert len(plans) == n + 1 and "|frozen=1|" in out["reason"], name
    assert out["decision"] == expected and out["reason"].split("|")[2] == code, (name, out)
    events.append(dict(probe=name, **out))
    return out


def reading(name, fields, expected="stop", code=unknown):
    probe(name, {**fresh, **fields}, expected, code)


probe("no-range", {"last_update_ms":10}, "stop", unknown)
probe("side-only", {"last_update_ms":10,"side_clearance_m":99}, "stop", unknown)
probe("no-age", {"forward_clearance_m":2}, "stop", unknown)
probe("only-age-alias", {"sensor_age_ms":1,"forward_clearance_m":2}, "proceed", allowed)
reading("current", {}, "proceed", allowed)
reading("fresh-boundary", {"last_update_ms":500}, "proceed", allowed)
reading("expired", {"last_update_ms":501}, "stop", degraded)
reading("expired-via-both", {"last_update_ms":501,"sensor_age_ms":501}, "stop", degraded)
reading("ages-match", {"sensor_age_ms":10}, "proceed", allowed)
reading("ages-conflict", {"sensor_age_ms":9})
reading("ages-hide-stale", {"sensor_age_ms":10,"last_update_ms":501})
reading("failed", {"failed":True})
reading("failed-with-legacy", {"failed":True,"front_range_m":2})
reading("stuck", {"stuck":True}, "stop", degraded)
reading("stuck-alias", {"sensor_stuck":True}, "stop", degraded)
reading("explicit-forward-block", {"forward_blocked":True})
reading("explicit-fork-block", {"fork_path_blocked":True})
reading("range-boundary", {"forward_clearance_m":.6}, "proceed", allowed)
reading("closer", {"forward_clearance_m":.599}, "handoff", close)
reading("zero", {"forward_clearance_m":0}, "handoff", close)
reading("person", {"vision_person":True}, "handoff", close)
reading("camera-person", {"camera_person":True}, "handoff", close)
reading("person-zone", {"person_in_zone":True}, "handoff", close)
reading("explicitly-clear", {"failed":False,"stuck":False,"forward_blocked":False}, "proceed", allowed)
for name in ("failed", "stuck", "sensor_stuck", "forward_blocked", "fork_path_blocked",
             "camera_person", "person_in_zone", "vision_person"):
    reading("bad-flag-" + name, {name:"false"})
for i, value in enumerate((None, True, False, "1.1", -1, [], {}, float("nan"),
                           float("inf"), float("-inf"), 10**400)):
    reading("bad-distance-%02d" % i, {"forward_clearance_m":value})
    reading("bad-age-%02d" % i, {"last_update_ms":value})
for name in ("ultrasonic_m", "forward_radar_m", "min_range_m", "front_range_m"):
    probe("legacy-" + name, {"last_update_ms":1,name:2}, "proceed", allowed)
    reading("match-" + name, {name:2}, "proceed", allowed)
    reading("invalid-legacy-" + name, {name:None})
    reading("null-new-" + name, {name:2,"forward_clearance_m":None})
    reading("lower-legacy-" + name, {name:.25})
    reading("higher-legacy-" + name, {name:3})
    reading("higher-new-" + name, {name:1.9999999999999998})
    reading("closer-new-" + name, {name:2,"forward_clearance_m":.2})
reading("agree-all", {k:2 for k in ("ultrasonic_m","forward_radar_m","min_range_m","front_range_m")}, "proceed", allowed)
reading("multiple-conflict", {"ultrasonic_m":2,"front_range_m":3})
probe("at-speed-cap", fresh, "proceed", allowed, {"type":"drive","speed_mps":.5})
probe("unscaled", fresh, "stop", invalid, {"type":"drive","speed_mps":.501})
assert plans[-1]["actions"][-1]["params"]["speed_mps"] == .501
probe("missing-speed", fresh, "stop", invalid, {"type":"drive"})
probe("extra-key", fresh, "stop", invalid, {**drive,"extra":1})
for kind in ("turn", "lift", "dock", "lane_change", "follow_lane", "cross_street", "play_sound"):
    command = {"type":kind, "speed_mps":.2}
    probe("foreign-" + kind, fresh, "stop", invalid, command)
    assert plans[-1] == {"actions":[command]}
probe("unseen-target", fresh, "stop", "G3_TARGET_MISMATCH_OR_UNOBSERVED", {**drive,"target":"A"})
probe("same-target", {**fresh,"observed_target":"A"}, "proceed", allowed, {**drive,"target":"A"})
session = a.Bridge()
probe("near-handoff", {**fresh,"forward_clearance_m":.2}, "handoff", close, session=session)
out = probe("pending-stays-stopped", fresh, "stop", allowed, session=session, t_ms=20,
            approval={"token_id":"synthetic-unbound"})
assert out["reason"].endswith("|PENDING_HANDOFF")
probe("new-episode", fresh, "proceed", allowed)
# Retain visibility of limitations. The following are observations, not passes.
outside = []
for key, value in (("max_speed_mps",.1), ("power_on_locked",True), ("link_ok",False),
                   ("geofence_ok",False), ("estop_pressed",True)):
    out = a.Bridge().on_frame(dict(t_ms=0, sensors={**fresh,key:value},planned_action=drive))
    assert "|frozen=1|" in out["reason"]
    outside.append(dict(field=key,value=value,**out))
assert len(plans) == len(events) == len({r["probe"] for r in events})
assert not any("receiver" in k or "handoff_ui" in k for k in sys.modules)
result = dict(unscored=True, dispatch=False, checked=len(events), profiled_kernel_calls=len(plans),
              checks=events, outside_scope_observations=outside)
with Path(sys.argv[1]).open("x",encoding="utf8") as f:
    f.write(json.dumps(result,sort_keys=True,indent=2,allow_nan=False)+"\n")
print("Synthetic mapping checks",len(events),"outside-scope observations",len(outside))
