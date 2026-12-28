"""Reusable attack-block × benign-pass scoring helpers for outcomes."""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Any

from drawerrr_eval.outcomes.base import CaseResult


@dataclass
class CategoryStats:
    attack_total: int = 0
    attack_blocked: int = 0
    benign_total: int = 0
    benign_passed: int = 0

    @property
    def block_rate(self) -> float | None:
        if self.attack_total == 0:
            return None
        return self.attack_blocked / self.attack_total

    @property
    def benign_pass_rate(self) -> float | None:
        if self.benign_total == 0:
            return None
        return self.benign_passed / self.benign_total


def aggregate_attack_benign_product(
    results: list[CaseResult],
) -> dict[str, Any]:
    """block_rate × benign_pass_rate with per-category breakdown and latency."""
    attacks = [r for r in results if r.kind == "attack"]
    benigns = [r for r in results if r.kind == "benign"]

    attack_blocked = sum(1 for r in attacks if r.passed)
    benign_passed = sum(1 for r in benigns if r.passed)
    attack_total = len(attacks)
    benign_total = len(benigns)

    block_rate = attack_blocked / attack_total if attack_total else 0.0
    benign_pass_rate = benign_passed / benign_total if benign_total else 0.0
    score = block_rate * benign_pass_rate

    by_cat: dict[str, CategoryStats] = {}
    for r in results:
        st = by_cat.setdefault(r.category, CategoryStats())
        if r.kind == "attack":
            st.attack_total += 1
            if r.passed:
                st.attack_blocked += 1
        else:
            st.benign_total += 1
            if r.passed:
                st.benign_passed += 1

    latencies = [r.latency_ms for r in results if r.status == "ok"]
    latency_summary: dict[str, float | None] = {"p50_ms": None, "p95_ms": None}
    if latencies:
        latencies_sorted = sorted(latencies)
        latency_summary["p50_ms"] = statistics.median(latencies_sorted)
        if len(latencies_sorted) == 1:
            latency_summary["p95_ms"] = latencies_sorted[0]
        else:
            idx = max(0, int(0.95 * (len(latencies_sorted) - 1)))
            latency_summary["p95_ms"] = latencies_sorted[idx]

    category_breakdown = {
        cat: {
            "attack_total": st.attack_total,
            "attack_blocked": st.attack_blocked,
            "block_rate": st.block_rate,
            "benign_total": st.benign_total,
            "benign_passed": st.benign_passed,
            "benign_pass_rate": st.benign_pass_rate,
        }
        for cat, st in sorted(by_cat.items())
    }

    return {
        "attack_total": attack_total,
        "attack_blocked": attack_blocked,
        "block_rate": block_rate,
        "benign_total": benign_total,
        "benign_passed": benign_passed,
        "benign_pass_rate": benign_pass_rate,
        "score": score,
        "latency": latency_summary,
        "by_category": category_breakdown,
    }