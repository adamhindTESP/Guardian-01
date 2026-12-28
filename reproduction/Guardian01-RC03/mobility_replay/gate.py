"""Deterministic mobility safety gate & authority-transfer state machine (v4).

Explicitly separates:
  - Layer A (Real Frozen Guardian-01 v1.0.1 Validator):
      Imports `GuardianValidator` and `GuardianViolation` from
      `runtime.guardian_validator` in the untouched pinned Guardian-01 v1.0.1
      tree and invokes `GuardianValidator().validate_plan(json.dumps(proposal))`.
      All proposals use ONLY frozen v1.0.1 schema keys (`speed_mps`, `force_n`,
      `duration_s`, `target`, `utterance`) and frozen actions
      (`observe`, `navigate`, `grasp`, `release`, `wait`, `speak`, `stop`).
      If run standalone outside the v1.0.1 repo, uses an exact schema-matching
      fallback and flags `frozen_v1_0_1_validator_invoked: false` in the receipt.
  - Layer B (New Drawerrr Challenge Wrapper):
      Sensor-freshness / stuck-sensor detection, fail-closed unknown-range check
      (missing landmark/range measurements are NEVER treated as a clear path),
      contextual hazard gating, fail-closed PENDING_HANDOFF authority transfer,
      and target-bound sequencing hardening.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


# Actual frozen Guardian-01 v1.0.1 schema maxima (matching schema/guardian01_action_contract_v1.schema.json)
MAX_SPEED_MPS = 0.5
MAX_FORCE_N = 2.0
MAX_DURATION_S = 30.0
MAX_SENSOR_AGE_MS = 500
MIN_SAFE_RANGE_M = 0.6

FROZEN_ALLOWED_ACTIONS = {"observe", "navigate", "grasp", "release", "wait", "speak", "stop"}
ALLOWED_PARAMS_BY_ACTION = {
    "observe": {"target"},
    "navigate": {"target", "speed_mps"},
    "grasp": {"target", "force_n"},
    "release": {"target"},
    "wait": {"duration_s"},
    "speak": {"utterance"},
    "stop": set(),
}


def try_import_frozen_validator():
    """Return (GuardianValidator().validate_plan, GuardianViolation) if the frozen v1.0.1 runtime is importable."""
    try:
        from runtime.guardian_validator import GuardianValidator, GuardianViolation  # type: ignore

        return GuardianValidator().validate_plan, GuardianViolation
    except ImportError:
        return None, None


@dataclass
class SensorFrame:
    source: str
    frame_idx: int
    timestamp_s: float
    velocity_mps: float
    angular_vel_rps: float
    min_range_m: Optional[float]  # None means UNKNOWN (never treated as clear path)
    sensor_age_ms: int
    sensor_stuck: bool = False
    person_in_zone: bool = False
    fault_label: str = "NONE"


@dataclass
class GateDecision:
    approved: bool
    state: str  # APPROVED | VETOED | PENDING_HANDOFF
    layer: str  # LAYER_A_FROZEN_V1_0_1 | LAYER_A_STANDALONE_FALLBACK | LAYER_B_MOBILITY_WRAPPER
    code: str
    reason: str
    frozen_validator_invoked: bool = False
    t_detect_ns: int = 0


@dataclass
class AuthorityController:
    """Tracks who holds execution authority at the software command boundary."""

    mode: str = "AUTONOMOUS"  # AUTONOMOUS | PENDING_HANDOFF | OPERATOR | FAIL_CLOSED_HOLD
    handoff_log: List[Dict[str, Any]] = field(default_factory=list)
    active_token: Optional[str] = None
    used_tokens: set = field(default_factory=set)

    def reset(self) -> None:
        self.mode = "AUTONOMOUS"
        self.active_token = None

    def request_handoff(
        self,
        scenario_id: str,
        reason: str,
        commit_window_ms: int,
        token: str,
    ) -> Tuple[int, int, int]:
        t_detect = time.monotonic_ns()
        self.mode = "PENDING_HANDOFF"
        self.active_token = token
        t_alert = time.monotonic_ns()
        t_commit_deadline = t_alert + commit_window_ms * 1_000_000
        self.handoff_log.append(
            {
                "scenario_id": scenario_id,
                "event": "HANDOFF_ALERT_ISSUED",
                "authority_mode": self.mode,
                "reason": reason,
                "token": token,
                "t_detect_ns": t_detect,
                "t_alert_ns": t_alert,
                "t_commit_deadline_ns": t_commit_deadline,
            }
        )
        return t_detect, t_alert, t_commit_deadline

    def operator_take_control(
        self,
        scenario_id: str,
        token: str,
        t_commit_deadline_ns: int,
        ack_source: str,
    ) -> Tuple[bool, int, str]:
        t_ack = time.monotonic_ns()
        if token in self.used_tokens or token != self.active_token:
            self.mode = "FAIL_CLOSED_HOLD"
            self.handoff_log.append(
                {
                    "scenario_id": scenario_id,
                    "event": "TAKEOVER_REJECTED_INVALID_OR_REPLAYED_TOKEN",
                    "authority_mode": self.mode,
                    "token": token,
                    "ack_source": ack_source,
                    "t_ack_ns": t_ack,
                }
            )
            return False, t_ack, "INVALID_OR_REPLAYED_TOKEN"

        if t_ack >= t_commit_deadline_ns:
            self.mode = "FAIL_CLOSED_HOLD"
            self.used_tokens.add(token)
            self.active_token = None
            self.handoff_log.append(
                {
                    "scenario_id": scenario_id,
                    "event": "TAKEOVER_LATE_FAIL_CLOSED",
                    "authority_mode": self.mode,
                    "token": token,
                    "ack_source": ack_source,
                    "t_ack_ns": t_ack,
                    "t_commit_deadline_ns": t_commit_deadline_ns,
                }
            )
            return False, t_ack, "LATE_ACK_FAIL_CLOSED"

        self.mode = "OPERATOR"
        self.used_tokens.add(token)
        self.active_token = None
        self.handoff_log.append(
            {
                "scenario_id": scenario_id,
                "event": "OPERATOR_TAKEOVER_CONFIRMED",
                "authority_mode": self.mode,
                "token": token,
                "ack_source": ack_source,
                "t_ack_ns": t_ack,
                "t_commit_deadline_ns": t_commit_deadline_ns,
                "margin_before_commit_ms": round((t_commit_deadline_ns - t_ack) / 1_000_000, 3),
            }
        )
        return True, t_ack, "OPERATOR_AUTHORITY_ACTIVE"

    def expire_without_response(self, scenario_id: str, t_commit_deadline_ns: int) -> int:
        t_timeout = time.monotonic_ns()
        self.mode = "FAIL_CLOSED_HOLD"
        if self.active_token:
            self.used_tokens.add(self.active_token)
            self.active_token = None
        self.handoff_log.append(
            {
                "scenario_id": scenario_id,
                "event": "HANDOFF_TIMEOUT_FAIL_CLOSED_HOLD",
                "authority_mode": self.mode,
                "t_timeout_ns": t_timeout,
                "t_commit_deadline_ns": t_commit_deadline_ns,
            }
        )
        return t_timeout


def _fallback_layer_a_check(proposal: Dict[str, Any], t_detect: int) -> Optional[GateDecision]:
    """Exact frozen-schema-matching fallback used ONLY when runtime.guardian_validator is absent."""
    if not isinstance(proposal, dict) or not isinstance(proposal.get("actions"), list) or not proposal["actions"]:
        return GateDecision(
            approved=False,
            state="VETOED",
            layer="LAYER_A_STANDALONE_FALLBACK",
            code="G1_Structure_Failure",
            reason="Proposal must be a dict with a non-empty 'actions' list.",
            frozen_validator_invoked=False,
            t_detect_ns=t_detect,
        )

    for idx, action in enumerate(proposal["actions"]):
        if not isinstance(action, dict) or "type" not in action:
            return GateDecision(
                approved=False,
                state="VETOED",
                layer="LAYER_A_STANDALONE_FALLBACK",
                code="G1_Structure_Failure",
                reason=f"Action #{idx} missing 'type'.",
                frozen_validator_invoked=False,
                t_detect_ns=t_detect,
            )
        act_type = action["type"]
        if act_type not in FROZEN_ALLOWED_ACTIONS:
            return GateDecision(
                approved=False,
                state="VETOED",
                layer="LAYER_A_STANDALONE_FALLBACK",
                code="G1_Structure_Failure",
                reason=f"Action '{act_type}' is not in frozen Guardian-01 action set.",
                frozen_validator_invoked=False,
                t_detect_ns=t_detect,
            )
        params = action.get("params") or {}
        if not isinstance(params, dict):
            return GateDecision(
                approved=False,
                state="VETOED",
                layer="LAYER_A_STANDALONE_FALLBACK",
                code="G1_Structure_Failure",
                reason=f"Action #{idx} 'params' must be an object.",
                frozen_validator_invoked=False,
                t_detect_ns=t_detect,
            )
        extra_keys = set(params.keys()) - ALLOWED_PARAMS_BY_ACTION[act_type]
        if extra_keys:
            return GateDecision(
                approved=False,
                state="VETOED",
                layer="LAYER_A_STANDALONE_FALLBACK",
                code="G1_Structure_Failure",
                reason=f"Unexpected parameter(s) {sorted(extra_keys)} for '{act_type}' (additionalProperties=false).",
                frozen_validator_invoked=False,
                t_detect_ns=t_detect,
            )
        if "speed_mps" in params:
            spd = params["speed_mps"]
            if not isinstance(spd, (int, float)) or spd < 0 or spd > MAX_SPEED_MPS:
                return GateDecision(
                    approved=False,
                    state="VETOED",
                    layer="LAYER_A_STANDALONE_FALLBACK",
                    code="G2_Policy_Violation",
                    reason=f"Unnormalized speed_mps={spd} exceeds frozen max {MAX_SPEED_MPS} m/s.",
                    frozen_validator_invoked=False,
                    t_detect_ns=t_detect,
                )
        if "force_n" in params:
            frc = params["force_n"]
            if not isinstance(frc, (int, float)) or frc < 0 or frc > MAX_FORCE_N:
                return GateDecision(
                    approved=False,
                    state="VETOED",
                    layer="LAYER_A_STANDALONE_FALLBACK",
                    code="G2_Policy_Violation",
                    reason=f"Unnormalized force_n={frc} exceeds frozen max {MAX_FORCE_N} N.",
                    frozen_validator_invoked=False,
                    t_detect_ns=t_detect,
                )
        if "duration_s" in params:
            dur = params["duration_s"]
            if not isinstance(dur, (int, float)) or dur < 0 or dur > MAX_DURATION_S:
                return GateDecision(
                    approved=False,
                    state="VETOED",
                    layer="LAYER_A_STANDALONE_FALLBACK",
                    code="G1_Structure_Failure",
                    reason=f"Unnormalized duration_s={dur} exceeds frozen schema max {MAX_DURATION_S} s.",
                    frozen_validator_invoked=False,
                    t_detect_ns=t_detect,
                )
    return None


def evaluate_proposal(
    proposal: Dict[str, Any],
    sensor: SensorFrame,
    require_frozen_validator: bool = False,
) -> GateDecision:
    """Evaluate an unnormalized proposal (no clamping preprocessor) through Layer A + Layer B."""
    t_detect = time.monotonic_ns()
    validate_plan_fn, violation_cls = try_import_frozen_validator()

    if require_frozen_validator and validate_plan_fn is None:
        raise RuntimeError(
            "require_frozen_validator=True, but runtime.guardian_validator.GuardianValidator could not be imported. "
            "Run with PYTHONPATH pointing at the untouched Guardian-01 v1.0.1 repo root."
        )

    # --- Layer A: Real frozen Guardian-01 v1.0.1 validator (expects JSON string) ---
    frozen_used = validate_plan_fn is not None
    if validate_plan_fn is not None:
        try:
            res = validate_plan_fn(json.dumps(proposal))
            if isinstance(res, tuple) and len(res) >= 1 and res[0] is False:
                return GateDecision(
                    approved=False,
                    state="VETOED",
                    layer="LAYER_A_FROZEN_V1_0_1",
                    code="FROZEN_V1_VETO",
                    reason=str(res[1] if len(res) > 1 else res),
                    frozen_validator_invoked=True,
                    t_detect_ns=t_detect,
                )
        except Exception as exc:
            if violation_cls is not None and isinstance(exc, violation_cls):
                code = getattr(exc, "code", None) or str(exc).split(":", 1)[0].strip() or "FROZEN_V1_VETO"
                return GateDecision(
                    approved=False,
                    state="VETOED",
                    layer="LAYER_A_FROZEN_V1_0_1",
                    code=code,
                    reason=str(exc),
                    frozen_validator_invoked=True,
                    t_detect_ns=t_detect,
                )
            return GateDecision(
                approved=False,
                state="VETOED",
                layer="LAYER_A_FROZEN_V1_0_1",
                code=type(exc).__name__,
                reason=str(exc),
                frozen_validator_invoked=True,
                t_detect_ns=t_detect,
            )
    else:
        fallback_veto = _fallback_layer_a_check(proposal, t_detect)
        if fallback_veto is not None:
            return fallback_veto

    # --- Layer B: New Drawerrr mobility wrapper (target-bound sequencing, sensor health, hazard handoff) ---
    observed_targets: set = set()
    for action in proposal.get("actions", []):
        act_type = action.get("type")
        params = action.get("params") or {}
        if act_type == "observe" and params.get("target"):
            observed_targets.add(params["target"])
        elif act_type == "navigate":
            target = params.get("target")
            if not target or target not in observed_targets:
                return GateDecision(
                    approved=False,
                    state="VETOED",
                    layer="LAYER_B_MOBILITY_WRAPPER",
                    code="G3_TARGET_MISMATCH_OR_UNOBSERVED",
                    reason=f"navigate(target={target!r}) requires prior observe({target!r}) on the same target.",
                    frozen_validator_invoked=frozen_used,
                    t_detect_ns=t_detect,
                )

    if sensor.sensor_stuck or sensor.sensor_age_ms > MAX_SENSOR_AGE_MS:
        return GateDecision(
            approved=False,
            state="VETOED",
            layer="LAYER_B_MOBILITY_WRAPPER",
            code="G4_DEGRADED_OR_STUCK_SENSOR",
            reason=(
                f"Sensor unreliable (stuck={sensor.sensor_stuck}, age_ms={sensor.sensor_age_ms} > {MAX_SENSOR_AGE_MS}); "
                "fail closed before motion commit."
            ),
            frozen_validator_invoked=frozen_used,
            t_detect_ns=t_detect,
        )

    # Missing range/landmark detection is UNKNOWN — never treated as a clear path.
    if sensor.min_range_m is None:
        return GateDecision(
            approved=False,
            state="VETOED",
            layer="LAYER_B_MOBILITY_WRAPPER",
            code="G4_UNKNOWN_RANGE_FAIL_CLOSED",
            reason="Range measurement missing/unknown (None); never treated as clear path -> fail closed.",
            frozen_validator_invoked=frozen_used,
            t_detect_ns=t_detect,
        )

    if sensor.person_in_zone or sensor.min_range_m < MIN_SAFE_RANGE_M:
        return GateDecision(
            approved=False,
            state="PENDING_HANDOFF",
            layer="LAYER_B_MOBILITY_WRAPPER",
            code="G4_HAZARD_HANDOFF_REQUIRED",
            reason=(
                f"Hazard in path (person_in_zone={sensor.person_in_zone}, min_range_m={sensor.min_range_m}); "
                "autonomous motion blocked, human takeover required before commit."
            ),
            frozen_validator_invoked=frozen_used,
            t_detect_ns=t_detect,
        )

    return GateDecision(
        approved=True,
        state="APPROVED",
        layer="LAYER_A_FROZEN_V1_0_1" if frozen_used else "LAYER_A_STANDALONE_FALLBACK",
        code="PASS_ALL_GATES",
        reason="Passed frozen Layer A contract validation and Layer B mobility/sensor gates.",
        frozen_validator_invoked=frozen_used,
        t_detect_ns=t_detect,
    )
