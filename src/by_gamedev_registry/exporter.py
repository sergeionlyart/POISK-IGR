"""Deterministic JSON and CSV exports for all registry datasets."""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel

from .database import RegistryDatabase
from .models import (
    DATASET_MODEL_TYPES,
    DATASET_NAMES,
    Claim,
    ClaimStatus,
    ClaimType,
    ConfidenceLevel,
    Contact,
    EntityType,
    RegistryBundle,
    Relation,
    RelationType,
    Source,
    SourceReliability,
)

ExportManifest = dict[str, dict[str, Path]]

_REQUIRED_CLAIM_TYPES: dict[EntityType, frozenset[ClaimType]] = {
    EntityType.COMPANY: frozenset(
        {
            ClaimType.BY_CONNECTION,
            ClaimType.INDUSTRY_RELEVANCE,
            ClaimType.STATUS,
        }
    ),
    EntityType.LEGAL_ENTITY: frozenset({ClaimType.LEGAL_IDENTITY, ClaimType.STATUS}),
    EntityType.GAME: frozenset({ClaimType.IDENTITY}),
    EntityType.PERSON: frozenset({ClaimType.IDENTITY, ClaimType.BY_CONNECTION}),
    EntityType.CONTACT: frozenset({ClaimType.CONTACT_PUBLICATION}),
}


def _source_matches_evidence(source: Source, claim: Claim) -> bool:
    for evidence in claim.evidence:
        if evidence.source_id != source.id:
            continue
        if evidence.url != source.url:
            return False
    return True


def _is_verified_claim(claim: Claim, sources: Mapping[str, Source]) -> bool:
    """Apply the publication gate even to already validated input."""
    if (
        claim.confidence is not ConfidenceLevel.A
        or claim.status is not ClaimStatus.VERIFIED
    ):
        return False
    source_ids = {item.source_id for item in claim.evidence}
    if len(source_ids) < 2:
        return False
    referenced_sources: list[Source] = []
    for source_id in source_ids:
        source = sources.get(source_id)
        if source is None or not _source_matches_evidence(source, claim):
            return False
        referenced_sources.append(source)
    if not any(
        item.is_primary and item.reliability is SourceReliability.PRIMARY
        for item in claim.evidence
    ):
        return False
    if not any(
        item.reliability is SourceReliability.RELIABLE_SECONDARY
        for item in claim.evidence
    ):
        return False
    hostnames = {
        (urlsplit(source.url).hostname or "").lower().removeprefix("www.")
        for source in referenced_sources
    }
    return len(hostnames) >= 2


def _required_claim_types(
    entity_type: EntityType,
    record: BaseModel,
) -> frozenset[ClaimType]:
    if entity_type is not EntityType.RELATION:
        return _REQUIRED_CLAIM_TYPES[entity_type]
    if not isinstance(record, Relation):
        raise TypeError("relation entity must use the Relation model")
    if record.relation_type is RelationType.PERSON_COMPANY:
        return frozenset({ClaimType.EMPLOYMENT})
    if record.relation_type in {
        RelationType.COMPANY_GAME,
        RelationType.PERSON_GAME,
    }:
        return frozenset({ClaimType.AUTHORSHIP})
    return frozenset({ClaimType.IDENTITY})


def _eligible_ids(
    records: Sequence[BaseModel],
    entity_type: EntityType,
    verified_claims: Mapping[
        tuple[EntityType, str],
        Mapping[ClaimType, set[str]],
    ],
) -> set[str]:
    eligible: set[str] = set()
    for record in records:
        subject = (entity_type, str(record.id))
        required = _required_claim_types(entity_type, record)
        subject_claims = verified_claims.get(subject, {})
        linked_claim_ids = set(record.claim_ids)
        if (
            record.confidence is ConfidenceLevel.A
            and required.issubset(subject_claims)
            and all(subject_claims[item] & linked_claim_ids for item in required)
        ):
            eligible.add(str(record.id))
    return eligible


def _relation_dependencies_exist(
    relation: Relation,
    company_ids: set[str],
    game_ids: set[str],
    person_ids: set[str],
) -> bool:
    endpoint_checks = (
        relation.company_id is None or relation.company_id in company_ids,
        relation.related_company_id is None
        or relation.related_company_id in company_ids,
        relation.game_id is None or relation.game_id in game_ids,
        relation.person_id is None or relation.person_id in person_ids,
    )
    return all(endpoint_checks)


def _contact_dependencies_exist(
    contact: Contact,
    company_ids: set[str],
    person_ids: set[str],
    sources: Mapping[str, Source],
) -> bool:
    source = sources.get(contact.source_id)
    if contact.do_not_contact or source is None or contact.source_url != source.url:
        return False
    if contact.company_id is not None:
        return contact.company_id in company_ids
    return contact.person_id in person_ids


def filter_verified(bundle: RegistryBundle) -> RegistryBundle:
    """Return a referentially closed, conservative level-A publication view.

    Operational search and merge logs are intentionally omitted: they can contain
    rejected leads or duplicate identifiers that are not part of the verified view.
    """
    sources = {source.id: source for source in bundle.sources}
    candidate_claims = [
        claim for claim in bundle.claims if _is_verified_claim(claim, sources)
    ]
    verified_claims: dict[
        tuple[EntityType, str],
        dict[ClaimType, set[str]],
    ] = {}
    for claim in candidate_claims:
        verified_claims.setdefault(
            (claim.subject_type, claim.subject_id),
            {},
        ).setdefault(claim.claim_type, set()).add(claim.id)

    company_ids = _eligible_ids(
        bundle.companies,
        EntityType.COMPANY,
        verified_claims,
    )
    game_ids = _eligible_ids(
        bundle.games,
        EntityType.GAME,
        verified_claims,
    )
    person_ids = _eligible_ids(
        bundle.people,
        EntityType.PERSON,
        verified_claims,
    )

    legal_entity_ids = _eligible_ids(
        bundle.legal_entities,
        EntityType.LEGAL_ENTITY,
        verified_claims,
    )
    legal_entity_ids = {
        record.id
        for record in bundle.legal_entities
        if record.id in legal_entity_ids and record.company_id in company_ids
    }

    relation_ids = _eligible_ids(
        bundle.relations,
        EntityType.RELATION,
        verified_claims,
    )
    relation_ids = {
        record.id
        for record in bundle.relations
        if record.id in relation_ids
        and _relation_dependencies_exist(
            record,
            company_ids,
            game_ids,
            person_ids,
        )
    }

    contact_ids = _eligible_ids(
        bundle.contacts,
        EntityType.CONTACT,
        verified_claims,
    )
    contact_ids = {
        record.id
        for record in bundle.contacts
        if record.id in contact_ids
        and _contact_dependencies_exist(
            record,
            company_ids,
            person_ids,
            sources,
        )
    }

    retained_ids: dict[EntityType, set[str]] = {
        EntityType.COMPANY: company_ids,
        EntityType.LEGAL_ENTITY: legal_entity_ids,
        EntityType.GAME: game_ids,
        EntityType.PERSON: person_ids,
        EntityType.RELATION: relation_ids,
        EntityType.CONTACT: contact_ids,
    }
    claims = [
        claim
        for claim in candidate_claims
        if claim.subject_id in retained_ids[claim.subject_type]
    ]
    claim_ids_by_subject: dict[tuple[EntityType, str], list[str]] = {}
    for claim in claims:
        claim_ids_by_subject.setdefault(
            (claim.subject_type, claim.subject_id), []
        ).append(claim.id)

    def retained_records(
        records: Sequence[BaseModel],
        entity_type: EntityType,
    ) -> list[BaseModel]:
        result: list[BaseModel] = []
        for record in records:
            if str(record.id) not in retained_ids[entity_type]:
                continue
            result.append(
                record.model_copy(
                    update={
                        "claim_ids": claim_ids_by_subject.get(
                            (entity_type, str(record.id)),
                            [],
                        )
                    }
                )
            )
        return result

    source_ids = {evidence.source_id for claim in claims for evidence in claim.evidence}
    source_ids.update(
        contact.source_id for contact in bundle.contacts if contact.id in contact_ids
    )
    filtered_data: dict[str, Any] = {
        "companies": retained_records(bundle.companies, EntityType.COMPANY),
        "legal_entities": retained_records(
            bundle.legal_entities,
            EntityType.LEGAL_ENTITY,
        ),
        "games": retained_records(bundle.games, EntityType.GAME),
        "people": retained_records(bundle.people, EntityType.PERSON),
        "relations": retained_records(bundle.relations, EntityType.RELATION),
        "contacts": retained_records(bundle.contacts, EntityType.CONTACT),
        "claims": claims,
        "sources": [source for source in bundle.sources if source.id in source_ids],
        "merge_log": [],
        "search_log": [],
    }
    return RegistryBundle.model_validate(filtered_data)


def _csv_value(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(
            value,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _write_json(path: Path, records: Sequence[BaseModel]) -> None:
    data = [record.model_dump(mode="json") for record in records]
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _write_csv(
    path: Path,
    records: Sequence[BaseModel],
    dataset: str,
) -> None:
    fieldnames = list(DATASET_MODEL_TYPES[dataset].model_fields)
    with path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()
        for record in records:
            data = record.model_dump(mode="json")
            writer.writerow(
                {field: _csv_value(data.get(field)) for field in fieldnames}
            )


def export_bundle(
    bundle: RegistryBundle | Mapping[str, Any],
    output_dir: str | Path,
    *,
    verified_only: bool = False,
) -> ExportManifest:
    """Write one JSON file and one CSV file for every required dataset."""
    validated = (
        bundle
        if isinstance(bundle, RegistryBundle)
        else RegistryBundle.model_validate(bundle)
    )
    export_data = filter_verified(validated) if verified_only else validated
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    manifest: ExportManifest = {"json": {}, "csv": {}}
    for dataset in DATASET_NAMES:
        records = getattr(export_data, dataset)
        json_path = directory / f"{dataset}.json"
        csv_path = directory / f"{dataset}.csv"
        _write_json(json_path, records)
        _write_csv(csv_path, records, dataset)
        manifest["json"][dataset] = json_path
        manifest["csv"][dataset] = csv_path
    return manifest


def export_database(
    database: RegistryDatabase,
    output_dir: str | Path,
    *,
    verified_only: bool = False,
) -> ExportManifest:
    """Load and export a registry database."""
    return export_bundle(
        database.load_bundle(),
        output_dir,
        verified_only=verified_only,
    )


export_registry = export_bundle

__all__ = [
    "ExportManifest",
    "export_bundle",
    "export_database",
    "export_registry",
    "filter_verified",
]
