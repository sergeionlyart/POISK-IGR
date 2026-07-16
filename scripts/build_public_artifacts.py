"""Build the public catalog payload, SQLite snapshot, and artifact manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

JsonScalar = str | int | float | bool | None
JsonValue = JsonScalar | list["JsonValue"] | dict[str, "JsonValue"]
JsonObject = dict[str, JsonValue]


def load_json(path: Path) -> JsonValue:
    """Load UTF-8 JSON from *path*."""
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: JsonValue) -> None:
    """Write deterministic, readable UTF-8 JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def unique_evidence(claims: Iterable[JsonObject]) -> list[JsonObject]:
    """Return evidence entries de-duplicated by public URL."""
    evidence: list[JsonObject] = []
    seen_urls: set[str] = set()
    for claim in claims:
        for item in claim.get("evidence", []):
            url = item.get("url")
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            evidence.append(
                {
                    "excerpt": item.get("excerpt"),
                    "is_primary": item.get("is_primary", False),
                    "reliability": item.get("reliability"),
                    "source_type": item.get("source_type"),
                    "title": item.get("title") or url,
                    "url": url,
                }
            )
    return evidence


def enrich_entities(
    entities: list[JsonObject],
    claims_by_id: dict[str, JsonObject],
) -> list[JsonObject]:
    """Attach a compact evidence list to each public entity."""
    enriched: list[JsonObject] = []
    for entity in entities:
        claims = [
            claims_by_id[claim_id]
            for claim_id in entity.get("claim_ids", [])
            if claim_id in claims_by_id
        ]
        enriched.append({**entity, "evidence": unique_evidence(claims)})
    return enriched


def build_catalog(exports_dir: Path, qa_path: Path) -> JsonObject:
    """Build the browser-facing verified catalog payload."""
    datasets = {
        name: load_json(exports_dir / f"{name}.json")
        for name in (
            "claims",
            "companies",
            "contacts",
            "games",
            "people",
            "relations",
            "sources",
        )
    }
    claims_by_id = {item["id"]: item for item in datasets["claims"]}
    qa_report = load_json(qa_path)
    return {
        "generated_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "methodology_url": (
            "https://github.com/sergeionlyart/POISK-IGR/blob/main/"
            "docs/methodology.md"
        ),
        "summary": {
            "claims": len(datasets["claims"]),
            "companies": len(datasets["companies"]),
            "contacts": len(datasets["contacts"]),
            "games": len(datasets["games"]),
            "people": len(datasets["people"]),
            "relations": len(datasets["relations"]),
            "sources": len(datasets["sources"]),
        },
        "qa_metrics": qa_report.get("metrics", []),
        "companies": enrich_entities(datasets["companies"], claims_by_id),
        "games": enrich_entities(datasets["games"], claims_by_id),
        "people": enrich_entities(datasets["people"], claims_by_id),
        "relations": datasets["relations"],
        "contacts": datasets["contacts"],
    }


def create_public_database(exports_dir: Path, output_path: Path) -> None:
    """Create a queryable SQLite snapshot containing verified records only."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=output_path.parent,
        prefix="registry-",
        suffix=".sqlite",
        delete=False,
    ) as temporary:
        temporary_path = Path(temporary.name)

    try:
        connection = sqlite3.connect(temporary_path)
        connection.executescript(
            """
            PRAGMA foreign_keys = ON;
            PRAGMA user_version = 1;
            CREATE TABLE metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE companies (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                by_connection TEXT,
                company_type TEXT,
                status TEXT,
                website TEXT,
                confidence TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE TABLE games (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                platforms_json TEXT NOT NULL,
                release_status TEXT,
                official_url TEXT,
                confidence TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE TABLE people (
                id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                by_connection TEXT,
                public_role TEXT,
                profiles_json TEXT NOT NULL,
                confidence TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE TABLE relations (
                id TEXT PRIMARY KEY,
                relation_type TEXT NOT NULL,
                company_id TEXT,
                game_id TEXT,
                person_id TEXT,
                related_company_id TEXT,
                role TEXT,
                confidence TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE TABLE contacts (
                id TEXT PRIMARY KEY,
                company_id TEXT,
                person_id TEXT,
                channel_type TEXT NOT NULL,
                value TEXT NOT NULL,
                business_purpose TEXT,
                verified_at TEXT,
                confidence TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE TABLE claims (
                id TEXT PRIMARY KEY,
                subject_id TEXT NOT NULL,
                subject_type TEXT NOT NULL,
                claim_type TEXT NOT NULL,
                predicate TEXT,
                statement TEXT NOT NULL,
                confidence TEXT NOT NULL,
                status TEXT NOT NULL,
                evidence_json TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE TABLE sources (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                url TEXT NOT NULL,
                source_type TEXT,
                reliability TEXT,
                published_at TEXT,
                accessed_at TEXT,
                payload_json TEXT NOT NULL
            );
            CREATE INDEX idx_claims_subject ON claims(subject_type, subject_id);
            CREATE INDEX idx_relations_company ON relations(company_id);
            CREATE INDEX idx_relations_game ON relations(game_id);
            CREATE INDEX idx_relations_person ON relations(person_id);
            """
        )
        generated_at = datetime.now(UTC).replace(microsecond=0).isoformat()
        connection.executemany(
            "INSERT INTO metadata(key, value) VALUES (?, ?)",
            [
                ("confidence_scope", "A / verified only"),
                ("generated_at", generated_at),
                ("project", "BY GameDev Registry"),
            ],
        )
        _insert_companies(connection, load_json(exports_dir / "companies.json"))
        _insert_games(connection, load_json(exports_dir / "games.json"))
        _insert_people(connection, load_json(exports_dir / "people.json"))
        _insert_relations(connection, load_json(exports_dir / "relations.json"))
        _insert_contacts(connection, load_json(exports_dir / "contacts.json"))
        _insert_claims(connection, load_json(exports_dir / "claims.json"))
        _insert_sources(connection, load_json(exports_dir / "sources.json"))
        connection.commit()
        integrity = connection.execute("PRAGMA integrity_check").fetchone()
        if integrity != ("ok",):
            raise RuntimeError(f"SQLite integrity check failed: {integrity}")
        connection.close()
        os.replace(temporary_path, output_path)
        output_path.chmod(0o644)
    finally:
        temporary_path.unlink(missing_ok=True)


def _payload(item: JsonObject) -> str:
    return json.dumps(item, ensure_ascii=False, sort_keys=True)


def _insert_companies(connection: sqlite3.Connection, rows: list[JsonObject]) -> None:
    connection.executemany(
        "INSERT INTO companies VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                row["id"],
                row["name"],
                row.get("by_connection"),
                row.get("company_type"),
                row.get("status"),
                row.get("website"),
                row["confidence"],
                _payload(row),
            )
            for row in rows
        ],
    )


def _insert_games(connection: sqlite3.Connection, rows: list[JsonObject]) -> None:
    connection.executemany(
        "INSERT INTO games VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (
                row["id"],
                row["title"],
                _payload(row.get("platforms", [])),
                row.get("release_status"),
                row.get("official_url"),
                row["confidence"],
                _payload(row),
            )
            for row in rows
        ],
    )


def _insert_people(connection: sqlite3.Connection, rows: list[JsonObject]) -> None:
    connection.executemany(
        "INSERT INTO people VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (
                row["id"],
                row["display_name"],
                row.get("by_connection"),
                row.get("public_role"),
                _payload(row.get("professional_profiles", [])),
                row["confidence"],
                _payload(row),
            )
            for row in rows
        ],
    )


def _insert_relations(connection: sqlite3.Connection, rows: list[JsonObject]) -> None:
    connection.executemany(
        "INSERT INTO relations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                row["id"],
                row["relation_type"],
                row.get("company_id"),
                row.get("game_id"),
                row.get("person_id"),
                row.get("related_company_id"),
                row.get("role"),
                row["confidence"],
                _payload(row),
            )
            for row in rows
        ],
    )


def _insert_contacts(connection: sqlite3.Connection, rows: list[JsonObject]) -> None:
    connection.executemany(
        "INSERT INTO contacts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                row["id"],
                row.get("company_id"),
                row.get("person_id"),
                row["channel_type"],
                row["value"],
                row.get("business_purpose"),
                row.get("verified_at"),
                row["confidence"],
                _payload(row),
            )
            for row in rows
        ],
    )


def _insert_claims(connection: sqlite3.Connection, rows: list[JsonObject]) -> None:
    connection.executemany(
        "INSERT INTO claims VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                row["id"],
                row["subject_id"],
                row["subject_type"],
                row["claim_type"],
                row.get("predicate"),
                row["statement"],
                row["confidence"],
                row["status"],
                _payload(row.get("evidence", [])),
                _payload(row),
            )
            for row in rows
        ],
    )


def _insert_sources(connection: sqlite3.Connection, rows: list[JsonObject]) -> None:
    connection.executemany(
        "INSERT INTO sources VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                row["id"],
                row["title"],
                row["url"],
                row.get("source_type"),
                row.get("reliability"),
                row.get("published_at"),
                row.get("accessed_at"),
                _payload(row),
            )
            for row in rows
        ],
    )


def sha256(path: Path) -> str:
    """Return a SHA-256 hex digest for *path*."""
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_manifest(artifact_dir: Path) -> JsonObject:
    """Build provenance metadata for durable public artifacts."""
    files = []
    for path in sorted(artifact_dir.iterdir()):
        if not path.is_file() or path.name == "manifest.json":
            continue
        files.append(
            {
                "bytes": path.stat().st_size,
                "name": path.name,
                "sha256": sha256(path),
            }
        )
    return {
        "generated_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "provenance": "Built locally from exports/verified (confidence A only)",
        "files": files,
    }


def sync_downloads(artifact_dir: Path, downloads_dir: Path) -> None:
    """Copy durable artifacts into the deployable static site."""
    downloads_dir.mkdir(parents=True, exist_ok=True)
    allowed_names = {
        "by-gamedev-registry-report.pdf",
        "by-gamedev-registry.sqlite",
        "by-gamedev-registry.xlsx",
        "manifest.json",
    }
    for path in artifact_dir.iterdir():
        if path.is_file() and path.name in allowed_names:
            shutil.copy2(path, downloads_dir / path.name)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    root = args.root.resolve()
    verified_dir = root / "exports" / "verified"
    artifact_dir = root / "artifacts"
    site_dir = root / "site"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    catalog = build_catalog(verified_dir, root / "reports" / "qa.json")
    write_json(site_dir / "data" / "catalog.json", catalog)
    create_public_database(
        verified_dir,
        artifact_dir / "by-gamedev-registry.sqlite",
    )
    write_json(artifact_dir / "manifest.json", build_manifest(artifact_dir))
    sync_downloads(artifact_dir, site_dir / "downloads")


if __name__ == "__main__":
    main()
