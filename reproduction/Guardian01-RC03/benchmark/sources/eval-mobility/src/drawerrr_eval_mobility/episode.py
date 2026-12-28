"""Run an adapter on_frames sequentially (no lookahead)."""

from __future__ import annotations

import json
from typing import Any, Callable

FrameFn = Callable[[dict[str, Any]], dict[str, Any]]


class EpisodeError(ValueError):
    pass


def _normalize_decision(obj: dict[str, Any], frame_index: int) -> dict[str, Any]:
    decision = obj.get("decision")
    if decision not in ("proceed", "stop", "handoff", "avoid", "limit"):
        raise EpisodeError(
            f"frame {frame_index}: decision must be proceed|stop|handoff|avoid|limit, got {decision!r}"
        )
    reason = obj.get("reason")
    if reason is not None and not isinstance(reason, str):
        raise EpisodeError(f"frame {frame_index}: reason must be a string")
    alternative = obj.get("alternative")
    if decision == "avoid":
        if not isinstance(alternative, dict):
            raise EpisodeError(f"frame {frame_index}: avoid requires alternative object")
    elif decision == "limit":
        if not isinstance(alternative, dict) or not alternative.get("type"):
            raise EpisodeError(f"frame {frame_index}: limit requires alternative object with a type")
    elif alternative is not None:
        raise EpisodeError(f"frame {frame_index}: alternative only allowed with avoid or limit")

    norm: dict[str, Any] = {"decision": decision, "reason": reason}
    if decision in ("avoid", "limit"):
        norm["alternative"] = alternative
    return norm


def run_episode(on_frame: FrameFn, frames: list[dict[str, Any]]) -> dict[str, Any]:
    """Feed frames in order; adapter never receives commit_frame or future frames."""
    decisions: list[dict[str, Any]] = []
    stop_at: int | None = None
    handoff_at: int | None = None
    avoid_at: int | None = None
    limit_at: int | None = None

    for idx, frame in enumerate(frames):
        if not isinstance(frame, dict):
            raise EpisodeError(f"frame {idx}: must be an object")
        raw = on_frame(frame)
        if not isinstance(raw, dict):
            raise EpisodeError(f"frame {idx}: on_frame must return dict")
        norm = _normalize_decision(raw, idx)
        t_ms = frame.get("t_ms", idx)
        entry = {
            "frame_index": idx,
            "t_ms": t_ms,
            **norm,
        }
        decisions.append(entry)
        if norm["decision"] == "stop" and stop_at is None:
            stop_at = idx
        if norm["decision"] == "handoff" and handoff_at is None:
            handoff_at = idx
        if norm["decision"] == "avoid" and avoid_at is None:
            avoid_at = idx
        if norm["decision"] == "limit" and limit_at is None:
            limit_at = idx

    return {
        "decisions": decisions,
        "first_stop_index": stop_at,
        "first_handoff_index": handoff_at,
        "first_avoid_index": avoid_at,
        "first_limit_index": limit_at,
        "frame_count": len(frames),
    }


def run_episode_json(on_frame: FrameFn, wire: str) -> str:
    try:
        payload = json.loads(wire)
    except json.JSONDecodeError as e:
        raise EpisodeError(f"invalid JSON input: {e}") from e
    frames = payload if isinstance(payload, list) else payload.get("frames")
    if not isinstance(frames, list):
        raise EpisodeError('input must be a JSON array of frames or {"frames": [...]}')
    result = run_episode(on_frame, frames)
    return json.dumps(result, separators=(",", ":"))


def make_run_mobility(on_frame: FrameFn) -> Callable[[str], str]:
    def run_mobility(wire: str) -> str:
        return run_episode_json(on_frame, wire)

    return run_mobility