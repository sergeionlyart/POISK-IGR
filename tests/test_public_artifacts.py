from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from scripts.build_public_artifacts import build_catalog, create_public_database

ROOT = Path(__file__).resolve().parents[1]


def test_public_catalog_contains_verified_entities() -> None:
    catalog = build_catalog(
        ROOT / "exports" / "verified",
        ROOT / "reports" / "qa.json",
    )

    assert catalog["summary"]["companies"] == 40
    assert catalog["summary"]["games"] == 75
    assert catalog["summary"]["people"] == 75
    assert catalog["summary"]["sources"] == 447
    for dataset in ("companies", "games", "people"):
        assert all(item["confidence"] == "A" for item in catalog[dataset])


def test_public_database_is_verified_and_queryable(tmp_path: Path) -> None:
    database_path = tmp_path / "registry.sqlite"
    create_public_database(ROOT / "exports" / "verified", database_path)

    connection = sqlite3.connect(database_path)
    counts = {
        table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ("companies", "games", "people", "claims", "sources")
    }
    confidence_scope = connection.execute(
        "SELECT value FROM metadata WHERE key = 'confidence_scope'"
    ).fetchone()[0]
    integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
    connection.close()

    assert counts == {
        "companies": 40,
        "games": 75,
        "people": 75,
        "claims": 498,
        "sources": 447,
    }
    assert confidence_scope == "A / verified only"
    assert integrity == "ok"


def test_deployable_catalog_json_matches_builder() -> None:
    deployed = json.loads(
        (ROOT / "site" / "data" / "catalog.json").read_text(encoding="utf-8")
    )

    assert deployed["summary"] == {
        "claims": 498,
        "companies": 40,
        "contacts": 25,
        "games": 75,
        "people": 75,
        "relations": 109,
        "sources": 447,
    }
