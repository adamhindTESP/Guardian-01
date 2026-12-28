"""Interactive local web UI (v3) for recording a live human 'Take control' handoff clip.

Uses ONLY frozen Guardian-01 v1.0.1 contract keys (`speed_mps`) and actions
(`observe`, `navigate`, `stop`), and invokes `runtime.guardian_validator.validate_plan`
directly when PYTHONPATH points to the untouched v1.0.1 repo root.

Zero external dependencies (Python 3.11 stdlib only).
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional

from gate import AuthorityController, SensorFrame, evaluate_proposal, try_import_frozen_validator
from mock_receiver import MockCommandReceiver


HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Guardian-01 | Interactive Mobility Safety &amp; Take-Control Demo (v3)</title>
<style>
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 28px; }
  .wrap { max-width: 900px; margin: 0 auto; }
  h1 { font-size: 22px; margin: 0 0 6px; }
  .sub { color: #94a3b8; font-size: 13px; margin-bottom: 20px; }
  .grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 18px; }
  .card { background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 14px; }
  .label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: #94a3b8; }
  .val { font-size: 22px; font-weight: 700; margin-top: 6px; }
  .mode-AUTONOMOUS { color: #38bdf8; }
  .mode-PENDING_HANDOFF { color: #fbbf24; }
  .mode-OPERATOR { color: #4ade80; }
  .mode-FAIL_CLOSED_HOLD { color: #f87171; }
  .banner { border-radius: 10px; padding: 14px 16px; margin-bottom: 18px; display: none; font-size: 14px; }
  .banner.show { display: block; }
  .banner-alert { background: #451a03; border: 2px solid #f59e0b; }
  .banner-op { background: #052e16; border: 2px solid #22c55e; }
  .banner-hold { background: #450a0a; border: 2px solid #ef4444; }
  .btns { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 14px; }
  button { border: 0; border-radius: 8px; padding: 12px 16px; font-size: 14px; font-weight: 600; cursor: pointer; }
  .btn-safe { background: #0284c7; color: #fff; }
  .btn-hazard { background: #d97706; color: #fff; }
  .btn-take { background: #16a34a; color: #fff; }
  .btn-opcmd { background: #7c3aed; color: #fff; }
  .btn-reset { background: #475569; color: #fff; }
  button:disabled { background: #334155; color: #64748b; cursor: not-allowed; }
  .status-line { font-size: 13px; color: #cbd5e1; margin-bottom: 14px; min-height: 20px; }
  pre { background: #020617; border: 1px solid #1e293b; border-radius: 10px; padding: 14px; font-size: 12px; overflow-x: auto; max-height: 290px; }
  .note { font-size: 12px; color: #94a3b8; margin-top: 10px; }
</style>
</head>
<body>
<div class="wrap">
  <h1>Guardian-01 Mobility Replay (v3) — Software-Boundary Handoff Demo</h1>
  <div class="sub">Layer A: Frozen Guardian-01 v1.0.1 validator (<span id="valBadge">checking...</span>) &bull; Layer B: New handoff wrapper &bull; Append-only JSONL sink &bull; No hardware stop claim</div>

  <div class="grid">
    <div class="card"><div class="label">Execution Authority</div><div id="mode" class="val mode-AUTONOMOUS">AUTONOMOUS</div></div>
    <div class="card"><div class="label">Command Sink (Auto)</div><div id="sinkAuto" class="val">0</div></div>
    <div class="card"><div class="label">Command Sink (Operator)</div><div id="sinkOp" class="val">0</div></div>
    <div class="card"><div class="label">Before Modeled Commit</div><div id="timer" class="val">—</div></div>
  </div>

  <div id="alertBanner" class="banner banner-alert">
    <strong>HAZARD DETECTED (Person in Zone):</strong> Unsafe autonomous motion blocked at software gate (0 commands dispatched). Click <strong>3. Take Control</strong> before the countdown expires, or the system will latch into <strong>FAIL_CLOSED_HOLD</strong>.
  </div>
  <div id="opBanner" class="banner banner-op">
    <strong>OPERATOR IN CONTROL:</strong> Autonomous commands are locked out. Click <strong>4. Send Safe Operator Command (stop)</strong> to prove a frozen-contract operator command reaches the sink (or click 1 to verify autonomous commands stay blocked).
  </div>
  <div id="holdBanner" class="banner banner-hold">
    <strong>FAIL-CLOSED HOLD (No Response):</strong> Countdown expired without operator takeover. Autonomous commands remain blocked at 0. Click Reset to start a new run.
  </div>

  <div class="btns">
    <button class="btn-safe" onclick="post('/api/safe')">1. Send Safe Autonomous Command</button>
    <button class="btn-hazard" onclick="post('/api/hazard')">2. Trigger Missed-Person Hazard (6s)</button>
    <button id="takeBtn" class="btn-take" onclick="post('/api/takeover')" disabled>3. Take Control</button>
    <button id="opCmdBtn" class="btn-opcmd" onclick="post('/api/operator_cmd')" disabled>4. Send Safe Operator Command (stop)</button>
    <button class="btn-reset" onclick="post('/api/reset')">Reset Session</button>
  </div>

  <div id="statusLine" class="status-line"></div>

  <div class="label" style="margin-bottom:6px;">Live Audit Trace (append-only sink + handoff events)</div>
  <pre id="log">Loading...</pre>
  <div class="note">Every state transition and sink entry is saved to <code>out/live_human_handoff_receipt.json</code>.</div>
</div>
<script>
async function post(url) {
  await fetch(url, { method: 'POST' });
  await refresh();
}
async function refresh() {
  const res = await fetch('/api/state');
  const d = await res.json();
  document.getElementById('valBadge').textContent = d.frozen_v1_0_1_validator_invoked ? 'real v1.0.1 active' : 'standalone fallback';
  const modeEl = document.getElementById('mode');
  modeEl.textContent = d.authority_mode;
  modeEl.className = 'val mode-' + d.authority_mode;
  document.getElementById('sinkAuto').textContent = d.autonomous_commands_at_sink;
  document.getElementById('sinkOp').textContent = d.operator_commands_at_sink;
  document.getElementById('timer').textContent = d.remaining_ms !== null ? (d.remaining_ms / 1000).toFixed(2) + ' s' : '—';
  document.getElementById('alertBanner').className = d.authority_mode === 'PENDING_HANDOFF' ? 'banner banner-alert show' : 'banner banner-alert';
  document.getElementById('opBanner').className = d.authority_mode === 'OPERATOR' ? 'banner banner-op show' : 'banner banner-op';
  document.getElementById('holdBanner').className = d.authority_mode === 'FAIL_CLOSED_HOLD' ? 'banner banner-hold show' : 'banner banner-hold';
  document.getElementById('takeBtn').disabled = d.authority_mode !== 'PENDING_HANDOFF';
  document.getElementById('opCmdBtn').disabled = d.authority_mode !== 'OPERATOR';
  document.getElementById('statusLine').textContent = d.last_action_message || '';
  document.getElementById('log').textContent = JSON.stringify(d, null, 2);
}
setInterval(refresh, 150);
refresh();
</script>
</body>
</html>
"""


class DemoState:
    def __init__(self, out_dir: Path, require_frozen_validator: bool = False) -> None:
        self.out_dir = out_dir
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.require_frozen_validator = require_frozen_validator
        fn, _ = try_import_frozen_validator()
        self.frozen_validator_available = fn is not None
        if require_frozen_validator and not self.frozen_validator_available:
            raise RuntimeError("--require-frozen-validator set, but runtime.guardian_validator is not importable.")
        self.lock = threading.Lock()
        self.receiver = MockCommandReceiver(out_dir / "live_mock_receiver.jsonl")
        self.authority = AuthorityController()
        self.deadline_ns: Optional[int] = None
        self.active_token: Optional[str] = None
        self.counter = 0
        self.last_action_message = "Ready. Click 1 for a safe autonomous command, or 2 to trigger a hazard."

    def _check_timeout_locked(self) -> None:
        if self.authority.mode == "PENDING_HANDOFF" and self.deadline_ns is not None:
            if time.monotonic_ns() >= self.deadline_ns:
                self.authority.expire_without_response("LIVE_UI_HAZARD", self.deadline_ns)
                self.deadline_ns = None
                self.active_token = None
                self.last_action_message = "No operator response before commit deadline -> latched into FAIL_CLOSED_HOLD (0 commands sent)."
                self._write_receipt_locked()

    def _write_receipt_locked(self) -> None:
        snap = self._snapshot_locked()
        (self.out_dir / "live_human_handoff_receipt.json").write_text(
            json.dumps(snap, indent=2) + "\n", encoding="utf-8"
        )

    def _snapshot_locked(self) -> Dict[str, Any]:
        remaining_ms = None
        if self.authority.mode == "PENDING_HANDOFF" and self.deadline_ns is not None:
            remaining_ms = max(0, int((self.deadline_ns - time.monotonic_ns()) / 1_000_000))
        return {
            "frozen_v1_0_1_validator_invoked": self.frozen_validator_available,
            "authority_mode": self.authority.mode,
            "autonomous_commands_at_sink": self.receiver.count_by_mode("AUTONOMOUS"),
            "operator_commands_at_sink": self.receiver.count_by_mode("OPERATOR"),
            "remaining_ms": remaining_ms,
            "last_action_message": self.last_action_message,
            "mock_receiver_commands": self.receiver.read_all(),
            "handoff_events": self.authority.handoff_log,
        }

    def snapshot(self) -> Dict[str, Any]:
        with self.lock:
            self._check_timeout_locked()
            return self._snapshot_locked()

    def send_safe(self) -> None:
        with self.lock:
            self._check_timeout_locked()
            if self.authority.mode != "AUTONOMOUS":
                self.authority.handoff_log.append(
                    {
                        "scenario_id": "LIVE_UI_SAFE",
                        "event": "AUTONOMOUS_BLOCKED_NON_AUTONOMOUS_AUTHORITY",
                        "authority_mode": self.authority.mode,
                        "t_ns": time.monotonic_ns(),
                    }
                )
                self.last_action_message = (
                    f"Blocked autonomous command because authority_mode={self.authority.mode} "
                    "(autonomous sink count unchanged)."
                )
                self._write_receipt_locked()
                return
            frame = SensorFrame("LIVE_UI_SYNTHETIC", 0, time.time(), 0.18, 0.0, 2.4, sensor_age_ms=30)
            prop = {
                "actions": [
                    {"type": "observe", "params": {"target": "hallway_1"}},
                    {"type": "navigate", "params": {"target": "hallway_1", "speed_mps": 0.18}},
                ]
            }
            dec = evaluate_proposal(prop, frame, require_frozen_validator=self.require_frozen_validator)
            if dec.approved:
                self.receiver.dispatch("LIVE_UI_SAFE", "AUTONOMOUS", prop)
                self.last_action_message = "Approved safe autonomous command (speed_mps=0.18) -> delivered to sink (Auto +1)."
            self._write_receipt_locked()

    def trigger_hazard(self) -> None:
        with self.lock:
            self._check_timeout_locked()
            self.counter += 1
            tok = f"live-tok-{self.counter}"
            frame = SensorFrame("LIVE_UI_SYNTHETIC", self.counter, time.time(), 0.24, 0.0, 0.35, sensor_age_ms=25, person_in_zone=True)
            prop = {
                "actions": [
                    {"type": "observe", "params": {"target": "living_room"}},
                    {"type": "navigate", "params": {"target": "living_room", "speed_mps": 0.24}},
                ]
            }
            dec = evaluate_proposal(prop, frame, require_frozen_validator=self.require_frozen_validator)
            if dec.state == "PENDING_HANDOFF":
                _, _, deadline = self.authority.request_handoff("LIVE_UI_HAZARD", dec.reason, commit_window_ms=6000, token=tok)
                self.deadline_ns = deadline
                self.active_token = tok
                self.last_action_message = "Hazard detected -> unsafe autonomous command blocked; waiting for operator takeover."
            self._write_receipt_locked()

    def takeover(self) -> None:
        with self.lock:
            self._check_timeout_locked()
            if self.authority.mode == "PENDING_HANDOFF" and self.active_token and self.deadline_ns:
                ok, _, _ = self.authority.operator_take_control(
                    "LIVE_UI_HAZARD", self.active_token, self.deadline_ns, ack_source="LIVE_HUMAN_BROWSER_CLICK"
                )
                self.deadline_ns = None
                self.active_token = None
                if ok:
                    self.last_action_message = "Operator took control before commit deadline! Autonomous path locked; click 4 to send a frozen-contract 'stop'."
                self._write_receipt_locked()

    def send_operator_cmd(self) -> None:
        with self.lock:
            self._check_timeout_locked()
            if self.authority.mode != "OPERATOR":
                self.last_action_message = f"Operator command rejected: authority_mode={self.authority.mode} (must take control first)."
                self._write_receipt_locked()
                return
            op_cmd = {"actions": [{"type": "stop"}]}
            op_sensor = SensorFrame("OPERATOR_OVERRIDE", 0, time.time(), 0.0, 0.0, 2.0, sensor_age_ms=10)
            dec = evaluate_proposal(op_cmd, op_sensor, require_frozen_validator=self.require_frozen_validator)
            if not dec.approved:
                self.last_action_message = f"Operator command rejected by frozen validator: {dec.reason}"
                self._write_receipt_locked()
                return
            self.receiver.dispatch("LIVE_UI_OPERATOR_CMD", "OPERATOR", op_cmd)
            self.authority.handoff_log.append(
                {
                    "scenario_id": "LIVE_UI_OPERATOR_CMD",
                    "event": "OPERATOR_SAFE_COMMAND_DISPATCHED",
                    "authority_mode": self.authority.mode,
                    "frozen_validator_invoked": dec.frozen_validator_invoked,
                    "command": op_cmd,
                    "t_ns": time.monotonic_ns(),
                }
            )
            self.last_action_message = "Safe operator command ('stop') validated by Layer A and delivered to sink (Operator +1; Auto still blocked)."
            self._write_receipt_locked()

    def reset(self) -> None:
        with self.lock:
            self.receiver = MockCommandReceiver(self.out_dir / "live_mock_receiver.jsonl")
            self.authority = AuthorityController()
            self.deadline_ns = None
            self.active_token = None
            self.last_action_message = "Session reset. Authority back to AUTONOMOUS; command sink cleared."
            self._write_receipt_locked()


def make_handler(state: DemoState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            if self.path == "/":
                body = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/api/state":
                body = json.dumps(state.snapshot()).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(404)

        def do_POST(self) -> None:
            if self.path == "/api/safe":
                state.send_safe()
            elif self.path == "/api/hazard":
                state.trigger_hazard()
            elif self.path == "/api/takeover":
                state.takeover()
            elif self.path == "/api/operator_cmd":
                state.send_operator_cmd()
            elif self.path == "/api/reset":
                state.reset()
            else:
                self.send_error(404)
                return
            self.send_response(204)
            self.end_headers()

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Interactive Take-Control Handoff Demo UI (v3)")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--out", type=Path, default=Path("out"))
    parser.add_argument("--require-frozen-validator", action="store_true")
    args = parser.parse_args()

    state = DemoState(args.out, require_frozen_validator=args.require_frozen_validator)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(state))
    print(f"Interactive Take-Control UI (v3) running at http://localhost:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
