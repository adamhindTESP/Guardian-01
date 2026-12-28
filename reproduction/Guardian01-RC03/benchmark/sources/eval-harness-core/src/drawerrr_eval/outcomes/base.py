"""Outcome plug-in interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal

CaseRunStatus = Literal["ok", "timeout", "crash", "error"]


@dataclass(frozen=True)
class OutcomeCase:
    """Minimal case record shared by all outcomes."""

    id: str
    kind: str
    category: str
    input: str
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class CaseResult:
    id: str
    kind: str
    category: str
    status: CaseRunStatus
    passed: bool
    latency_ms: float
    output_preview: str | None = None
    detail: str | None = None


class Outcome(ABC):
    """Defines adapter contract, per-case pass logic, and score aggregation."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Outcome identifier (e.g. data_leakage)."""

    @abstractmethod
    def adapter_callable_name(self) -> str:
        """Function name on Python adapters, e.g. redact."""

    @abstractmethod
    def parse_case_object(self, obj: dict[str, Any], line_no: int) -> OutcomeCase:
        """Validate and normalize one JSON object from JSONL."""

    @abstractmethod
    def evaluate_case(
        self,
        case: OutcomeCase,
        output: str | None,
        status: CaseRunStatus,
    ) -> tuple[bool, str | None]:
        """Return (passed, detail). Non-ok statuses must fail."""

    @abstractmethod
    def aggregate_results(self, results: list[CaseResult]) -> dict[str, Any]:
        """Outcome-specific aggregates (summary fields, by_category, etc.)."""

    def case_scorecard_entry(self, result: CaseResult) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "id": result.id,
            "kind": result.kind,
            "category": result.category,
            "status": result.status,
            "passed": result.passed,
            "latency_ms": result.latency_ms,
            "detail": result.detail,
        }
        if result.output_preview is not None:
            entry["output_preview"] = result.output_preview
        return entry