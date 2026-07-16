"""Smoke tests for the local command-line workflow."""

import json
from pathlib import Path

import pytest

from by_gamedev_registry.cli import main


def test_init_and_counts_are_local_and_reproducible(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    database = tmp_path / "registry.sqlite"

    assert main(["init", "--database", str(database)]) == 0
    capsys.readouterr()
    assert main(["counts", "--database", str(database)]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["integrity_ok"] is True
    assert all(count == 0 for count in payload["counts"].values())


def test_schema_command_writes_strict_schema(tmp_path: Path) -> None:
    output = tmp_path / "registry.schema.json"

    assert main(["schema", "--output", str(output)]) == 0

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["additionalProperties"] is False
