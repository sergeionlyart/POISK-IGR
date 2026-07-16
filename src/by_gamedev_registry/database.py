"""SQLite persistence for validated registry bundles."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from pathlib import Path
from types import TracebackType
from typing import Any, Self

from pydantic import BaseModel

from .models import DATASET_NAMES, RegistryBundle

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    archived_url TEXT,
    title TEXT NOT NULL,
    source_type TEXT NOT NULL,
    reliability TEXT NOT NULL,
    published_at TEXT,
    accessed_at TEXT NOT NULL,
    is_public INTEGER NOT NULL CHECK (is_public = 1),
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS companies (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    company_type TEXT NOT NULL,
    status TEXT NOT NULL,
    by_connection TEXT NOT NULL,
    confidence TEXT NOT NULL CHECK (confidence IN ('A', 'B', 'C')),
    website TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS games (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    release_status TEXT NOT NULL,
    release_at TEXT,
    confidence TEXT NOT NULL CHECK (confidence IN ('A', 'B', 'C')),
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS people (
    id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    by_connection TEXT NOT NULL,
    confidence TEXT NOT NULL CHECK (confidence IN ('A', 'B', 'C')),
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS legal_entities (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL,
    legal_name TEXT NOT NULL,
    country_code TEXT NOT NULL,
    registration_number TEXT,
    status TEXT NOT NULL,
    confidence TEXT NOT NULL CHECK (confidence IN ('A', 'B', 'C')),
    payload TEXT NOT NULL,
    FOREIGN KEY (company_id) REFERENCES companies(id)
        ON UPDATE CASCADE ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS relations (
    id TEXT PRIMARY KEY,
    relation_type TEXT NOT NULL,
    company_id TEXT,
    game_id TEXT,
    person_id TEXT,
    related_company_id TEXT,
    role TEXT NOT NULL,
    confidence TEXT NOT NULL CHECK (confidence IN ('A', 'B', 'C')),
    payload TEXT NOT NULL,
    FOREIGN KEY (company_id) REFERENCES companies(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (game_id) REFERENCES games(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (person_id) REFERENCES people(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (related_company_id) REFERENCES companies(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CHECK (
        (relation_type = 'company_game'
            AND company_id IS NOT NULL AND game_id IS NOT NULL
            AND person_id IS NULL AND related_company_id IS NULL)
        OR
        (relation_type = 'person_company'
            AND company_id IS NOT NULL AND person_id IS NOT NULL
            AND game_id IS NULL AND related_company_id IS NULL)
        OR
        (relation_type = 'person_game'
            AND person_id IS NOT NULL AND game_id IS NOT NULL
            AND company_id IS NULL AND related_company_id IS NULL)
        OR
        (relation_type = 'company_company'
            AND company_id IS NOT NULL AND related_company_id IS NOT NULL
            AND company_id <> related_company_id
            AND game_id IS NULL AND person_id IS NULL)
    )
);

CREATE TABLE IF NOT EXISTS contacts (
    id TEXT PRIMARY KEY,
    company_id TEXT,
    person_id TEXT,
    channel_type TEXT NOT NULL CHECK (channel_type IN (
        'corporate_email', 'contact_form', 'work_email', 'linkedin',
        'professional_website', 'github', 'artstation', 'itch_io'
    )),
    value TEXT NOT NULL,
    business_purpose TEXT NOT NULL,
    verified_at TEXT NOT NULL,
    source_id TEXT NOT NULL,
    source_url TEXT NOT NULL,
    do_not_contact INTEGER NOT NULL,
    is_public INTEGER NOT NULL CHECK (is_public = 1),
    confidence TEXT NOT NULL CHECK (confidence IN ('A', 'B', 'C')),
    payload TEXT NOT NULL,
    FOREIGN KEY (company_id) REFERENCES companies(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (person_id) REFERENCES people(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (source_id) REFERENCES sources(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CHECK ((company_id IS NOT NULL) <> (person_id IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS claims (
    id TEXT PRIMARY KEY,
    subject_type TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    company_id TEXT,
    legal_entity_id TEXT,
    game_id TEXT,
    person_id TEXT,
    relation_id TEXT,
    contact_id TEXT,
    claim_type TEXT NOT NULL,
    predicate TEXT NOT NULL,
    asserted_value_json TEXT,
    statement TEXT NOT NULL,
    confidence TEXT NOT NULL CHECK (confidence IN ('A', 'B', 'C')),
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    reviewed_at TEXT,
    reviewed_by TEXT,
    independent_reviewed_at TEXT,
    independent_reviewed_by TEXT,
    payload TEXT NOT NULL,
    FOREIGN KEY (company_id) REFERENCES companies(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (legal_entity_id) REFERENCES legal_entities(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (game_id) REFERENCES games(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (person_id) REFERENCES people(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (relation_id) REFERENCES relations(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (contact_id) REFERENCES contacts(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CHECK (
        (subject_type = 'company' AND company_id = subject_id
            AND legal_entity_id IS NULL AND game_id IS NULL
            AND person_id IS NULL AND relation_id IS NULL
            AND contact_id IS NULL)
        OR
        (subject_type = 'legal_entity' AND legal_entity_id = subject_id
            AND company_id IS NULL AND game_id IS NULL
            AND person_id IS NULL AND relation_id IS NULL
            AND contact_id IS NULL)
        OR
        (subject_type = 'game' AND game_id = subject_id
            AND company_id IS NULL AND legal_entity_id IS NULL
            AND person_id IS NULL AND relation_id IS NULL
            AND contact_id IS NULL)
        OR
        (subject_type = 'person' AND person_id = subject_id
            AND company_id IS NULL AND legal_entity_id IS NULL
            AND game_id IS NULL AND relation_id IS NULL
            AND contact_id IS NULL)
        OR
        (subject_type = 'relation' AND relation_id = subject_id
            AND company_id IS NULL AND legal_entity_id IS NULL
            AND game_id IS NULL AND person_id IS NULL
            AND contact_id IS NULL)
        OR
        (subject_type = 'contact' AND contact_id = subject_id
            AND company_id IS NULL AND legal_entity_id IS NULL
            AND game_id IS NULL AND person_id IS NULL
            AND relation_id IS NULL)
    )
);

CREATE TABLE IF NOT EXISTS claim_evidence (
    claim_id TEXT NOT NULL,
    position INTEGER NOT NULL CHECK (position >= 0),
    source_id TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    source_type TEXT NOT NULL,
    reliability TEXT NOT NULL,
    published_at TEXT,
    accessed_at TEXT NOT NULL,
    excerpt TEXT NOT NULL,
    is_primary INTEGER NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (claim_id, position),
    FOREIGN KEY (claim_id) REFERENCES claims(id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    FOREIGN KEY (source_id) REFERENCES sources(id)
        ON UPDATE CASCADE ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS merge_log (
    id TEXT PRIMARY KEY,
    entity_type TEXT NOT NULL,
    duplicate_id TEXT NOT NULL,
    canonical_id TEXT NOT NULL,
    decision TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    manual_review INTEGER NOT NULL,
    payload TEXT NOT NULL,
    CHECK (duplicate_id <> canonical_id)
);

CREATE TABLE IF NOT EXISTS search_log (
    id TEXT PRIMARY KEY,
    query TEXT NOT NULL,
    language TEXT NOT NULL,
    source_family TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    agent_name TEXT NOT NULL,
    payload TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_legal_entities_company
    ON legal_entities(company_id);
CREATE INDEX IF NOT EXISTS idx_relations_company ON relations(company_id);
CREATE INDEX IF NOT EXISTS idx_relations_game ON relations(game_id);
CREATE INDEX IF NOT EXISTS idx_relations_person ON relations(person_id);
CREATE INDEX IF NOT EXISTS idx_contacts_company ON contacts(company_id);
CREATE INDEX IF NOT EXISTS idx_contacts_person ON contacts(person_id);
CREATE INDEX IF NOT EXISTS idx_claims_subject ON claims(subject_type, subject_id);
CREATE INDEX IF NOT EXISTS idx_claim_evidence_source
    ON claim_evidence(source_id);
"""


def _payload(model: BaseModel, *, exclude: set[str] | None = None) -> str:
    data = model.model_dump(mode="json", exclude=exclude or set())
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


class RegistryDatabase:
    """Owns one SQLite connection and imports bundles atomically."""

    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        self._connection = sqlite3.connect(self.path)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self.initialize()

    @property
    def connection(self) -> sqlite3.Connection:
        """Expose the connection for read-only diagnostics and reports."""
        return self._connection

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def initialize(self) -> None:
        """Create the schema without replacing existing data."""
        self._connection.executescript(SCHEMA_SQL)

    def close(self) -> None:
        self._connection.close()

    def import_bundle(
        self,
        bundle: RegistryBundle | Mapping[str, Any],
    ) -> dict[str, int]:
        """Idempotently upsert one bundle in a single SQLite transaction."""
        validated = (
            bundle
            if isinstance(bundle, RegistryBundle)
            else RegistryBundle.model_validate(bundle)
        )
        with self._connection:
            self._import_sources(validated)
            self._import_companies(validated)
            self._import_games(validated)
            self._import_people(validated)
            self._import_legal_entities(validated)
            self._import_relations(validated)
            self._import_contacts(validated)
            self._import_claims(validated)
            self._import_merge_log(validated)
            self._import_search_log(validated)
        return {dataset: len(getattr(validated, dataset)) for dataset in DATASET_NAMES}

    def upsert_bundle(
        self,
        bundle: RegistryBundle | Mapping[str, Any],
    ) -> dict[str, int]:
        """Compatibility alias for :meth:`import_bundle`."""
        return self.import_bundle(bundle)

    def load_bundle(self) -> RegistryBundle:
        """Load all ten datasets and revalidate the reconstructed bundle."""
        data: dict[str, list[dict[str, Any]]] = {}
        for table in DATASET_NAMES:
            if table == "claims":
                data[table] = self._load_claims()
            else:
                data[table] = self._load_payload_rows(table)
        return RegistryBundle.model_validate(data)

    def counts(self) -> dict[str, int]:
        """Return persisted record counts for the ten public datasets."""
        return {
            table: int(
                self._connection.execute(
                    f"SELECT COUNT(*) FROM {table}"  # noqa: S608
                ).fetchone()[0]
            )
            for table in DATASET_NAMES
        }

    def integrity_check(self) -> bool:
        result = self._connection.execute("PRAGMA integrity_check").fetchone()
        foreign_keys = self._connection.execute("PRAGMA foreign_key_check").fetchall()
        return result is not None and result[0] == "ok" and not foreign_keys

    def _upsert(self, table: str, values: Mapping[str, Any]) -> None:
        columns = tuple(values)
        placeholders = ", ".join("?" for _ in columns)
        updates = ", ".join(
            f"{column} = excluded.{column}" for column in columns if column != "id"
        )
        sql = (
            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders}) "
            f"ON CONFLICT(id) DO UPDATE SET {updates}"
        )
        self._connection.execute(sql, tuple(values[column] for column in columns))

    def _import_sources(self, bundle: RegistryBundle) -> None:
        for record in bundle.sources:
            data = record.model_dump(mode="json")
            self._upsert(
                "sources",
                {
                    "id": record.id,
                    "url": record.url,
                    "archived_url": record.archived_url,
                    "title": record.title,
                    "source_type": record.source_type.value,
                    "reliability": record.reliability.value,
                    "published_at": data["published_at"],
                    "accessed_at": data["accessed_at"],
                    "is_public": int(record.is_public),
                    "payload": _payload(record),
                },
            )

    def _import_companies(self, bundle: RegistryBundle) -> None:
        for record in bundle.companies:
            data = record.model_dump(mode="json")
            self._upsert(
                "companies",
                {
                    "id": record.id,
                    "name": record.name,
                    "company_type": record.company_type.value,
                    "status": record.status.value,
                    "by_connection": record.by_connection.value,
                    "confidence": record.confidence.value,
                    "website": record.website,
                    "created_at": data["created_at"],
                    "updated_at": data["updated_at"],
                    "payload": _payload(record),
                },
            )

    def _import_games(self, bundle: RegistryBundle) -> None:
        for record in bundle.games:
            data = record.model_dump(mode="json")
            self._upsert(
                "games",
                {
                    "id": record.id,
                    "title": record.title,
                    "release_status": record.release_status.value,
                    "release_at": data["release_at"],
                    "confidence": record.confidence.value,
                    "payload": _payload(record),
                },
            )

    def _import_people(self, bundle: RegistryBundle) -> None:
        for record in bundle.people:
            self._upsert(
                "people",
                {
                    "id": record.id,
                    "display_name": record.display_name,
                    "by_connection": record.by_connection.value,
                    "confidence": record.confidence.value,
                    "payload": _payload(record),
                },
            )

    def _import_legal_entities(self, bundle: RegistryBundle) -> None:
        for record in bundle.legal_entities:
            self._upsert(
                "legal_entities",
                {
                    "id": record.id,
                    "company_id": record.company_id,
                    "legal_name": record.legal_name,
                    "country_code": record.country_code,
                    "registration_number": record.registration_number,
                    "status": record.status.value,
                    "confidence": record.confidence.value,
                    "payload": _payload(record),
                },
            )

    def _import_relations(self, bundle: RegistryBundle) -> None:
        for record in bundle.relations:
            self._upsert(
                "relations",
                {
                    "id": record.id,
                    "relation_type": record.relation_type.value,
                    "company_id": record.company_id,
                    "game_id": record.game_id,
                    "person_id": record.person_id,
                    "related_company_id": record.related_company_id,
                    "role": record.role,
                    "confidence": record.confidence.value,
                    "payload": _payload(record),
                },
            )

    def _import_contacts(self, bundle: RegistryBundle) -> None:
        for record in bundle.contacts:
            data = record.model_dump(mode="json")
            self._upsert(
                "contacts",
                {
                    "id": record.id,
                    "company_id": record.company_id,
                    "person_id": record.person_id,
                    "channel_type": record.channel_type.value,
                    "value": record.value,
                    "business_purpose": record.business_purpose,
                    "verified_at": data["verified_at"],
                    "source_id": record.source_id,
                    "source_url": record.source_url,
                    "do_not_contact": int(record.do_not_contact),
                    "is_public": int(record.is_public),
                    "confidence": record.confidence.value,
                    "payload": _payload(record),
                },
            )

    def _import_claims(self, bundle: RegistryBundle) -> None:
        for record in bundle.claims:
            data = record.model_dump(mode="json")
            subject_columns = {
                "company_id": None,
                "legal_entity_id": None,
                "game_id": None,
                "person_id": None,
                "relation_id": None,
                "contact_id": None,
            }
            subject_columns[f"{record.subject_type.value}_id"] = record.subject_id
            values: dict[str, Any] = {
                "id": record.id,
                "subject_type": record.subject_type.value,
                "subject_id": record.subject_id,
                **subject_columns,
                "claim_type": record.claim_type.value,
                "predicate": record.predicate,
                "asserted_value_json": json.dumps(
                    data["asserted_value"],
                    ensure_ascii=False,
                    separators=(",", ":"),
                    sort_keys=True,
                ),
                "statement": record.statement,
                "confidence": record.confidence.value,
                "status": record.status.value,
                "created_at": data["created_at"],
                "reviewed_at": data["reviewed_at"],
                "reviewed_by": record.reviewed_by,
                "independent_reviewed_at": data["independent_reviewed_at"],
                "independent_reviewed_by": record.independent_reviewed_by,
                "payload": _payload(record, exclude={"evidence"}),
            }
            self._upsert("claims", values)
            self._connection.execute(
                "DELETE FROM claim_evidence WHERE claim_id = ?",
                (record.id,),
            )
            for position, evidence in enumerate(record.evidence):
                evidence_data = evidence.model_dump(mode="json")
                self._connection.execute(
                    """
                    INSERT INTO claim_evidence (
                        claim_id, position, source_id, url, title, source_type,
                        reliability, published_at, accessed_at, excerpt,
                        is_primary, payload
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.id,
                        position,
                        evidence.source_id,
                        evidence.url,
                        evidence.title,
                        evidence.source_type.value,
                        evidence.reliability.value,
                        evidence_data["published_at"],
                        evidence_data["accessed_at"],
                        evidence.excerpt,
                        int(evidence.is_primary),
                        _payload(evidence),
                    ),
                )

    def _import_merge_log(self, bundle: RegistryBundle) -> None:
        for record in bundle.merge_log:
            data = record.model_dump(mode="json")
            self._upsert(
                "merge_log",
                {
                    "id": record.id,
                    "entity_type": record.entity_type.value,
                    "duplicate_id": record.duplicate_id,
                    "canonical_id": record.canonical_id,
                    "decision": record.decision.value,
                    "decided_at": data["decided_at"],
                    "manual_review": int(record.manual_review),
                    "payload": _payload(record),
                },
            )

    def _import_search_log(self, bundle: RegistryBundle) -> None:
        for record in bundle.search_log:
            data = record.model_dump(mode="json")
            self._upsert(
                "search_log",
                {
                    "id": record.id,
                    "query": record.query,
                    "language": record.language,
                    "source_family": record.source_family,
                    "status": record.status.value,
                    "started_at": data["started_at"],
                    "finished_at": data["finished_at"],
                    "agent_name": record.agent_name,
                    "payload": _payload(record),
                },
            )

    def _load_payload_rows(self, table: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            f"SELECT payload FROM {table} ORDER BY id"  # noqa: S608
        ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def _load_claims(self) -> list[dict[str, Any]]:
        claims = self._connection.execute(
            "SELECT id, payload FROM claims ORDER BY id"
        ).fetchall()
        result: list[dict[str, Any]] = []
        for claim_row in claims:
            payload = json.loads(claim_row["payload"])
            evidence_rows = self._connection.execute(
                """
                SELECT payload FROM claim_evidence
                WHERE claim_id = ? ORDER BY position
                """,
                (claim_row["id"],),
            ).fetchall()
            payload["evidence"] = [
                json.loads(evidence["payload"]) for evidence in evidence_rows
            ]
            result.append(payload)
        return result


SQLiteRegistry = RegistryDatabase
RegistryDB = RegistryDatabase

__all__ = ["RegistryDB", "RegistryDatabase", "SCHEMA_SQL", "SQLiteRegistry"]
