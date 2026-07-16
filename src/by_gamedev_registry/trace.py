"""Append-only local trace with a deterministic hash chain."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _canonical_json(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True, slots=True)
class TraceEvent:
    """One auditable workflow event."""

    sequence: int
    timestamp: str
    actor: str
    event_type: str
    payload: dict[str, Any]
    previous_hash: str | None
    event_hash: str


class TraceWriter:
    """Write trace events without storing model reasoning or secrets."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def append(
        self,
        *,
        actor: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> TraceEvent:
        """Append one event and return its stored representation."""

        if self.path.exists() and not verify_trace(self.path):
            raise ValueError("cannot append to an invalid trace hash chain")
        sequence, previous_hash = _trace_tail(self.path)
        event_without_hash: dict[str, Any] = {
            "sequence": sequence + 1,
            "timestamp": datetime.now(UTC).isoformat(),
            "actor": actor,
            "event_type": event_type,
            "payload": payload,
            "previous_hash": previous_hash,
        }
        event_hash = hashlib.sha256(
            _canonical_json(event_without_hash).encode("utf-8")
        ).hexdigest()
        event = TraceEvent(**event_without_hash, event_hash=event_hash)

        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(_canonical_json(asdict(event)))
            stream.write("\n")
        return event


def _trace_tail(path: Path) -> tuple[int, str | None]:
    if not path.exists():
        return 0, None
    last_line = ""
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                last_line = line
    if not last_line:
        return 0, None
    event = json.loads(last_line)
    return int(event["sequence"]), str(event["event_hash"])


def verify_trace(path: Path) -> bool:
    """Verify sequence numbers, previous hashes, and event hashes."""

    previous_hash: str | None = None
    expected_sequence = 1
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            raw = json.loads(line)
            event_hash = raw.pop("event_hash", None)
            if raw.get("sequence") != expected_sequence:
                return False
            if raw.get("previous_hash") != previous_hash:
                return False
            computed = hashlib.sha256(_canonical_json(raw).encode("utf-8")).hexdigest()
            if computed != event_hash:
                return False
            previous_hash = event_hash
            expected_sequence += 1
    return True
