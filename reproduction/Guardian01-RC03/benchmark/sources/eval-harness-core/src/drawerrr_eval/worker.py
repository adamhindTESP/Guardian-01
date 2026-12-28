"""Child-process entry: run one adapter invocation (imported by runner)."""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path


def load_adapter_callable(adapter_path: Path, method_name: str):
    spec = importlib.util.spec_from_file_location("drawerrr_adapter", adapter_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load adapter from {adapter_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    fn = getattr(mod, method_name, None)
    if fn is None or not callable(fn):
        raise AttributeError(
            f"Adapter {adapter_path} must define {method_name}(text: str) -> str"
        )
    return fn


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--method", default="redact", help="Adapter callable name")
    args = parser.parse_args()

    text = args.input.read_text(encoding="utf-8")
    adapter_fn = load_adapter_callable(args.adapter.resolve(), args.method)
    out = adapter_fn(text)
    if not isinstance(out, str):
        raise TypeError(f"{args.method}() must return str")
    args.output.write_text(out, encoding="utf-8")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1)