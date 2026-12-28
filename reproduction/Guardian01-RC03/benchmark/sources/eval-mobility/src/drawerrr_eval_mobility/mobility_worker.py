"""Subprocess bridge: stream frames to on_frame(action: dict) -> dict."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

from drawerrr_eval_mobility.episode import EpisodeError, run_episode


def load_on_frame(adapter_path: Path):
    spec = importlib.util.spec_from_file_location("drawerrr_mobility_adapter", adapter_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load adapter from {adapter_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    on_frame = getattr(mod, "on_frame", None)
    if on_frame is None or not callable(on_frame):
        raise AttributeError(f"Adapter {adapter_path} must define on_frame(frame: dict) -> dict")
    return on_frame


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    raw = args.input.read_text(encoding="utf-8")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as e:
        raise EpisodeError(f"invalid JSON input: {e}") from e
    frames = payload if isinstance(payload, list) else payload.get("frames")
    if not isinstance(frames, list):
        raise EpisodeError('input must be {"frames":[...]} or a frames array')

    result = run_episode(load_on_frame(args.adapter.resolve()), frames)
    args.output.write_text(json.dumps(result, separators=(",", ":")) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1)