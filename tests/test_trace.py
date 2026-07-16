import json
from pathlib import Path

import pytest

from by_gamedev_registry.trace import TraceWriter, verify_trace


def test_trace_hash_chain_detects_tampering(tmp_path: Path) -> None:
    path = tmp_path / "trace.jsonl"
    writer = TraceWriter(path)
    first = writer.append(actor="root", event_type="batch_started", payload={})
    second = writer.append(
        actor="verifier",
        event_type="claim_checked",
        payload={"claim_id": "claim_1"},
    )

    assert second.previous_hash == first.event_hash
    assert verify_trace(path)

    lines = path.read_text(encoding="utf-8").splitlines()
    tampered = json.loads(lines[0])
    tampered["actor"] = "unknown"
    lines[0] = json.dumps(tampered)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    assert not verify_trace(path)
    with pytest.raises(ValueError, match="invalid trace"):
        writer.append(actor="root", event_type="should_not_append", payload={})
