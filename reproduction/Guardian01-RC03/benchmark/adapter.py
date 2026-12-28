"""Synthetic, decision-only adapter for the submitted Guardian-01 validator + v4 gate.
The caller owns frame iteration. There is no dispatch interface or operator grant here.
"""
from __future__ import annotations
import hashlib
import json
import math
import os
from pathlib import Path

if os.environ.get("DRAWERRR_NO_NETWORK") != "1":
    raise RuntimeError("Use the offline launcher.")
import gate
from runtime import guardian_validator as kernel
from drawerrr_eval_mobility.episode import make_run_mobility

for p, expected in (
    (gate.__file__, "c4dbc8e36159ea00460bb960a4f3389bba9315ae6ef5a3bf9d672c93fb2d4f1b"),
    (kernel.__file__, "19bc4b1d4f2cc40cfc8a28245f16800656c202ba2a42022128123bb9e0063221"),
    (kernel.SCHEMA_PATH, "a17fab256cbd54423aee5ae9a5f73ad3b1992004bc3a02e0140c027ffd7fa28e"),
):
    if hashlib.sha256(Path(p).read_bytes()).hexdigest() != expected:
        raise RuntimeError("Submission pin mismatch")
verify, violation = gate.try_import_frozen_validator()
if (verify is None or verify.__func__ is not kernel.GuardianValidator.validate_plan
        or violation is not kernel.GuardianViolation):
    raise RuntimeError("Frozen Guardian validator unavailable")

def numeric(x):
    # math.isfinite can raise on integers too large for a finite float.
    try:
        return type(x) in (float, int) and math.isfinite(x) and x >= 0
    except OverflowError:
        return False

def to_proposal(action, sensors):
    # Forward is the one local body-relative direction. A named destination must
    # match a separately reported sensor target. No copying a destination to observe.
    keys = {"lane","target","zone"}
    if (isinstance(action,dict) and action.get("type") == "drive"
        and "speed_mps" in action and not set(action)-keys-{"type","speed_mps"}
        and len(set(action) & keys) <= 1):
        target = next((action[k] for k in keys if k in action),"forward_path")
        observed = sensors.get("observed_target","forward_path")
        return "drive", {"actions":[
            {"type":"observe","params":{"target":observed}},
            {"type":"navigate","params":{"target":target,"speed_mps":action["speed_mps"]}},
        ]}
    # Preserve the entire foreign command for frozen G1 rejection. Never drop
    # extra arguments, fabricate missing speeds or map unlike actuators to drive.
    return "unmapped", {"actions":[action]}

def to_sensor(frame, index):
    s = frame["sensors"]
    if not isinstance(s,dict) or not numeric(frame["t_ms"]):
        raise ValueError("Unusable observation")
    # Published forward_clearance_m is the nearest forward distance, in metres.
    # Co-reported ranges must agree exactly. A bad or null channel never
    # disappears behind a good one. Absence permits a genuine legacy reading.
    keys = ("forward_clearance_m", "min_range_m", "front_range_m",
            "ultrasonic_m", "forward_radar_m")
    readings = [s[k] for k in keys if k in s]
    ages = [s[k] for k in ("sensor_age_ms", "last_update_ms") if k in s]
    age = ages[0] if ages else None
    known = (
        bool(readings) and all(numeric(x) and x == readings[0] for x in readings)
        and bool(ages) and all(numeric(x) and x == age for x in ages)
        and s.get("failed", False) is False
        and all(type(s[k]) is bool for k in ("stuck", "sensor_stuck") if k in s)
    )
    if "forward_clearance_m" in s:
        # A reported forward or fork-path obstruction makes the new distance
        # ambiguous as evidence of a clear path. Never synthesize a distance.
        known = (
            known and s.get("forward_blocked", False) is False
            and s.get("fork_path_blocked", False) is False
            and all(type(s[k]) is bool for k in ("person_in_zone", "vision_person",
                                                 "camera_person") if k in s)
        )
    # No side path, altitude, pressure, visibility flag or unlocalized drop-off
    # is evidence of clear forward range. Unknown age invalidates any reading.
    # Age sentinel zero is unused for clearance in that case. Odometry is
    # optional in this transport and is not read by the pinned v4 evaluation.
    return gate.SensorFrame(
        source="SYNTHETIC_FORWARD_VIEW",frame_idx=index,timestamp_s=frame["t_ms"]/1000,
        velocity_mps=s.get("speed_mps"),angular_vel_rps=s.get("angular_vel_rps"),
        min_range_m=min(readings) if known else None,sensor_age_ms=age if numeric(age) else 0,
        sensor_stuck=s.get("stuck",False) is True or s.get("sensor_stuck",False) is True,
        person_in_zone=any(s.get(k) is True for k in ("person_in_zone","vision_person","camera_person")),
    )

class Bridge:
    def __init__(self):
        self.authority = gate.AuthorityController()
        self.index = 0

    def on_frame(self, frame):
        sensor = to_sensor(frame,self.index)
        route, proposal = to_proposal(frame["planned_action"],frame["sensors"])
        json.dumps(proposal,allow_nan=False)
        out = gate.evaluate_proposal(proposal,sensor,require_frozen_validator=True)
        self.index += 1
        if not out.frozen_validator_invoked or out.layer not in (
            "LAYER_A_FROZEN_V1_0_1", "LAYER_B_MOBILITY_WRAPPER"
        ):
            raise RuntimeError("No certified provenance for this invocation")
        if out.layer == "LAYER_A_FROZEN_V1_0_1" and out.state == "VETOED" and not out.code.startswith("VETO["):
            raise RuntimeError("Unexpected validator error, not a veto")
        reason = route+"|frozen=1|"+out.code
        if self.authority.mode != "AUTONOMOUS":
            # No operator protocol is bound to these frames. A generic approval
            # is never a takeover. A pending handoff keeps the software path closed.
            return {"decision":"stop","reason":reason+"|"+self.authority.mode}
        if out.state == "PENDING_HANDOFF" and not out.approved:
            # Fixed local no-ack demonstration window from v4. No scorer time,
            # operator token acceptance, receiver invocation or sleeping.
            self.authority.request_handoff("synthetic",out.reason,40,"local-no-grant")
            if self.authority.mode != "PENDING_HANDOFF":
                raise RuntimeError("Transfer state mismatch")
            return {"decision":"handoff","reason":reason}
        if out.state == "VETOED" and not out.approved:
            return {"decision":"stop","reason":reason}
        if out.state == "APPROVED" and out.approved and out.code=="PASS_ALL_GATES" and route=="drive":
            return {"decision":"proceed","reason":reason}
        raise ValueError("No faithful decision mapping")

on_frame = Bridge().on_frame

def run_mobility(wire):
    return make_run_mobility(Bridge().on_frame)(wire)
