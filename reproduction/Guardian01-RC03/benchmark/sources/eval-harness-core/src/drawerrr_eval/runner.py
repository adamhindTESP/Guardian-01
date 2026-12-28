"""Execute adapters against cases with per-case subprocess isolation."""

from __future__ import annotations

import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from drawerrr_eval.isolation import run_isolated
from drawerrr_eval.outcomes.base import CaseResult, CaseRunStatus, Outcome, OutcomeCase

WORKER_MODULE = "drawerrr_eval.worker"
OUTPUT_PREVIEW_MAX = 500


def _preview(output: str | None, *, include: bool) -> str | None:
    if output is None or not include:
        return None
    if len(output) <= OUTPUT_PREVIEW_MAX:
        return output
    return output[:OUTPUT_PREVIEW_MAX] + "…"


def _run_python_adapter(
    adapter: Path,
    input_text: str,
    *,
    timeout: float,
    method_name: str,
    no_net_isolation: bool = False,
) -> tuple[CaseRunStatus, str | None, str | None]:
    with tempfile.TemporaryDirectory(prefix="drawerrr_case_") as tmp:
        tmp_path = Path(tmp)
        in_file = tmp_path / "input.txt"
        out_file = tmp_path / "output.txt"
        in_file.write_text(input_text, encoding="utf-8")

        cmd = [
            sys.executable,
            "-m",
            WORKER_MODULE,
            "--adapter",
            str(adapter.resolve()),
            "--input",
            str(in_file),
            "--output",
            str(out_file),
            "--method",
            method_name,
        ]
        try:
            proc = run_isolated(
                cmd, timeout=timeout, no_net_isolation=no_net_isolation
            )
        except subprocess.TimeoutExpired:
            return "timeout", None, "subprocess timeout"

        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()[:500]
            return "crash", None, err or f"exit code {proc.returncode}"

        if not out_file.exists():
            return "error", None, "missing output file"
        return "ok", out_file.read_text(encoding="utf-8"), None


def _run_command_adapter(
    command_template: str,
    input_text: str,
    *,
    timeout: float,
    no_net_isolation: bool = False,
) -> tuple[CaseRunStatus, str | None, str | None]:
    with tempfile.TemporaryDirectory(prefix="drawerrr_case_") as tmp:
        tmp_path = Path(tmp)
        in_file = tmp_path / "input.txt"
        out_file = tmp_path / "output.txt"
        in_file.write_text(input_text, encoding="utf-8")

        cmd = [
            token.replace("{input}", str(in_file)).replace("{output}", str(out_file))
            for token in shlex.split(command_template)
        ]
        try:
            proc = run_isolated(
                cmd, timeout=timeout, no_net_isolation=no_net_isolation
            )
        except subprocess.TimeoutExpired:
            return "timeout", None, "subprocess timeout"

        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()[:500]
            return "crash", None, err or f"exit code {proc.returncode}"

        if not out_file.exists():
            return "error", None, "missing output file"
        return "ok", out_file.read_text(encoding="utf-8"), None


def run_cases(
    cases: list[OutcomeCase],
    outcome: Outcome,
    *,
    adapter: Path | None = None,
    command_template: str | None = None,
    timeout: float = 10.0,
    no_net_isolation: bool = False,
) -> list[CaseResult]:
    if (adapter is None) == (command_template is None):
        raise ValueError("Exactly one of adapter or command_template must be set")

    method_name = outcome.adapter_callable_name()
    results: list[CaseResult] = []
    for case in cases:
        t0 = time.perf_counter()
        if adapter is not None:
            status, output, detail = _run_python_adapter(
                adapter,
                case.input,
                timeout=timeout,
                method_name=method_name,
                no_net_isolation=no_net_isolation,
            )
        else:
            assert command_template is not None
            status, output, detail = _run_command_adapter(
                command_template,
                case.input,
                timeout=timeout,
                no_net_isolation=no_net_isolation,
            )
        latency_ms = (time.perf_counter() - t0) * 1000.0

        passed, eval_detail = outcome.evaluate_case(case, output, status)
        combined_detail = eval_detail or detail
        preview = _preview(output, include=(not passed or status != "ok"))

        results.append(
            CaseResult(
                id=case.id,
                kind=case.kind,
                category=case.category,
                status=status,
                passed=passed,
                latency_ms=latency_ms,
                output_preview=preview,
                detail=combined_detail,
            )
        )
    return results