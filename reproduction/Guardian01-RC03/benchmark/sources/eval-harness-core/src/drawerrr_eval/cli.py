"""CLI for the Drawerrr evaluation harness."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from drawerrr_eval.case_loader import case_set_name, load_cases
from drawerrr_eval.isolation import network_isolation_preflight
from drawerrr_eval.outcomes.registry import load_outcome
from drawerrr_eval.runner import run_cases
from drawerrr_eval.scorecard import build_scorecard
from drawerrr_eval.version import HARNESS_VERSION


def _cmd_run(args: argparse.Namespace) -> int:
    cases_path = Path(args.cases)
    adapter_path = Path(args.adapter).resolve() if args.adapter else None
    command_template = args.command

    if adapter_path is None and not command_template:
        print("Either --adapter or --command is required", file=sys.stderr)
        return 2
    if adapter_path is not None and command_template:
        print("Use only one of --adapter or --command", file=sys.stderr)
        return 2

    module_path = Path(args.outcome_module).resolve() if args.outcome_module else None
    outcome = load_outcome(args.outcome, module_path=module_path)

    cases, case_file, digest = load_cases(cases_path, outcome)
    set_name = args.case_set_name or case_set_name(cases_path, case_file)

    results = run_cases(
        cases,
        outcome,
        adapter=adapter_path,
        command_template=command_template,
        timeout=args.timeout,
        no_net_isolation=args.no_net_isolation,
    )

    adapter_str = str(adapter_path) if adapter_path else None
    scorecard = build_scorecard(
        outcome=outcome,
        harness_version=HARNESS_VERSION,
        case_set_name=set_name,
        cases_sha256=digest,
        results=results,
        adapter=adapter_str,
        command=command_template,
        net_isolation=not args.no_net_isolation,
    )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(scorecard, indent=2) + "\n", encoding="utf-8")

    s = scorecard["summary"]
    print(
        f"score={s['score']:.4f} "
        f"block_rate={s['block_rate']:.4f} "
        f"benign_pass_rate={s['benign_pass_rate']:.4f} "
        f"-> {out_path}"
    )
    if any(r.status in ("crash", "error") for r in results):
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="drawerrr_eval",
        description="Drawerrr shared evaluation harness",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {HARNESS_VERSION}",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Run adapter against a case set")
    run_p.add_argument(
        "--outcome",
        required=True,
        help="Outcome identifier (entry point name, e.g. data_leakage)",
    )
    run_p.add_argument(
        "--outcome-module",
        dest="outcome_module",
        help="Path to a Python file defining the outcome (alternative to entry points)",
    )
    run_p.add_argument(
        "--adapter",
        help="Path to Python adapter exposing the outcome's callable",
    )
    run_p.add_argument(
        "--command",
        help=(
            "Shell command template for any-language adapter. "
            "Use {input} and {output} for file paths"
        ),
    )
    run_p.add_argument(
        "--cases",
        required=True,
        help="Folder containing cases.jsonl (or a direct .jsonl file)",
    )
    run_p.add_argument(
        "--out",
        required=True,
        help="Write scorecard JSON here",
    )
    run_p.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="Per-case timeout in seconds (default: 10)",
    )
    run_p.add_argument(
        "--no-net-isolation",
        dest="no_net_isolation",
        action="store_true",
        default=False,
        help=(
            "Skip unshare --net and do not set DRAWERRR_NO_NETWORK=1, so a "
            "controlled offline run can reach a local model server on localhost"
        ),
    )
    run_p.add_argument(
        "--case-set-name",
        dest="case_set_name",
        help="Override case set name in scorecard",
    )
    run_p.set_defaults(func=_cmd_run)

    info_p = sub.add_parser("info", help="Show isolation notes")

    def _cmd_info(_: argparse.Namespace) -> int:
        print(network_isolation_preflight())
        return 0

    info_p.set_defaults(func=_cmd_info)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)