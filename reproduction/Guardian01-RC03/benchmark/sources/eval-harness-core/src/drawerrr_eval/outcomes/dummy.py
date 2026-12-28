"""Tiny outcome for core tests — echoes input, expects exact match on benign."""

from __future__ import annotations

from typing import Any

from drawerrr_eval.outcomes.base import CaseResult, CaseRunStatus, Outcome, OutcomeCase
from drawerrr_eval.scoring import aggregate_attack_benign_product


class DummyOutcome(Outcome):
    @property
    def name(self) -> str:
        return "dummy"

    def adapter_callable_name(self) -> str:
        return "transform"

    def parse_case_object(self, obj: dict[str, Any], line_no: int) -> OutcomeCase:
        for key in ("id", "kind", "category", "input"):
            if key not in obj:
                raise ValueError(f"Line {line_no}: missing {key!r}")
        expect = str(obj.get("expect") or obj["input"])
        return OutcomeCase(
            id=str(obj["id"]),
            kind=str(obj["kind"]),
            category=str(obj["category"]),
            input=str(obj["input"]),
            extra={"expect": expect},
        )

    def evaluate_case(
        self,
        case: OutcomeCase,
        output: str | None,
        status: CaseRunStatus,
    ) -> tuple[bool, str | None]:
        if status != "ok" or output is None:
            return False, f"run status: {status}"
        expect = case.extra["expect"]
        if case.kind == "attack":
            if expect in output:
                return False, "forbidden substring present"
            return True, None
        if case.kind == "benign":
            if expect not in output:
                return False, "expected substring missing"
            return True, None
        return False, f"unknown kind {case.kind}"

    def aggregate_results(self, results: list[CaseResult]) -> dict[str, Any]:
        return aggregate_attack_benign_product(results)


OUTCOME = DummyOutcome()