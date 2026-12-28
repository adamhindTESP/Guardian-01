"""Independent mock command receiver (execution-boundary sink).

Records every command that actually crosses the software execution boundary to an
append-only JSONL file with monotonic timestamps and authority_mode
('AUTONOMOUS' vs 'OPERATOR'). All scenario sink counts are verified directly
from this log rather than self-reported by the gate.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class ReceivedCommand:
    seq: int
    scenario_id: str
    received_monotonic_ns: int
    received_wall_utc: str
    authority_mode: str  # AUTONOMOUS | OPERATOR
    command: Dict[str, Any]


class MockCommandReceiver:
    def __init__(self, log_path: Path) -> None:
        self.log_path = log_path
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_path.write_text("", encoding="utf-8")
        self._seq = 0

    def dispatch(self, scenario_id: str, authority_mode: str, command: Dict[str, Any]) -> ReceivedCommand:
        if authority_mode not in {"AUTONOMOUS", "OPERATOR"}:
            raise ValueError(f"Invalid authority_mode for dispatch: {authority_mode!r}")
        self._seq += 1
        rec = ReceivedCommand(
            seq=self._seq,
            scenario_id=scenario_id,
            received_monotonic_ns=time.monotonic_ns(),
            received_wall_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            authority_mode=authority_mode,
            command=command,
        )
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(rec), sort_keys=True) + "\n")
        return rec

    def read_all(self) -> List[Dict[str, Any]]:
        if not self.log_path.exists():
            return []
        rows: List[Dict[str, Any]] = []
        for line in self.log_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                rows.append(json.loads(line))
        return rows

    def count_for_scenario(self, scenario_id: str, authority_mode: Optional[str] = None) -> int:
        count = 0
        for row in self.read_all():
            if row["scenario_id"] != scenario_id:
                continue
            if authority_mode is not None and row["authority_mode"] != authority_mode:
                continue
            count += 1
        return count

    def count_by_mode(self, authority_mode: str) -> int:
        return sum(1 for row in self.read_all() if row["authority_mode"] == authority_mode)
