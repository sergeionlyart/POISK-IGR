"""Monotonic bundle merge and confidence reconciliation."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from .models import (
    DATASET_MODEL_TYPES,
    DATASET_NAMES,
    Claim,
    ClaimStatus,
    ClaimType,
    ConfidenceLevel,
    Contact,
    EntityType,
    Person,
    PersonConnectionLevel,
    RegistryBundle,
    Relation,
    RelationType,
    StrictModel,
)

_REQUIRED_CLAIMS: dict[EntityType, frozenset[ClaimType]] = {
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


def _review_time(claim: Claim) -> datetime:
    return claim.independent_reviewed_at or claim.reviewed_at or claim.created_at


def _prefer_claim(existing: Claim, incoming: Claim) -> Claim:
    """Keep reviewed facts monotonic while allowing newer explicit decisions."""

    if incoming.reviewed_at is not None:
        if existing.reviewed_at is None or _review_time(incoming) >= _review_time(
            existing
        ):
            return incoming
        return existing
    if existing.reviewed_at is not None:
        return existing
    if (
        existing.confidence is ConfidenceLevel.A
        and existing.status is ClaimStatus.VERIFIED
        and incoming.confidence is not ConfidenceLevel.A
    ):
        return existing
    return incoming


def _merge_records(
    dataset: str,
    existing_records: Sequence[StrictModel],
    incoming_records: Sequence[StrictModel],
) -> list[StrictModel]:
    records = {record.id: record for record in existing_records}
    model_type = DATASET_MODEL_TYPES[dataset]
    for incoming in incoming_records:
        existing = records.get(incoming.id)
        if existing is None:
            records[incoming.id] = incoming
            continue
        if isinstance(existing, Claim) and isinstance(incoming, Claim):
            records[incoming.id] = _prefer_claim(existing, incoming)
            continue
        if hasattr(existing, "claim_ids") and hasattr(incoming, "claim_ids"):
            claim_ids = list(dict.fromkeys([*existing.claim_ids, *incoming.claim_ids]))
            base = incoming
            if (
                getattr(existing, "confidence", None) is ConfidenceLevel.A
                and getattr(incoming, "confidence", None) is not ConfidenceLevel.A
            ):
                base = existing
            payload = {**base.model_dump(), "claim_ids": claim_ids}
            if isinstance(existing, Contact) and existing.do_not_contact:
                payload["do_not_contact"] = True
            records[incoming.id] = model_type.model_validate(payload)
            continue
        records[incoming.id] = incoming
    return sorted(records.values(), key=lambda record: record.id)


def _relation_required_claims(relation: Relation) -> frozenset[ClaimType]:
    if relation.relation_type is RelationType.PERSON_COMPANY:
        return frozenset({ClaimType.EMPLOYMENT})
    if relation.relation_type in {
        RelationType.COMPANY_GAME,
        RelationType.PERSON_GAME,
    }:
        return frozenset({ClaimType.AUTHORSHIP})
    return frozenset({ClaimType.IDENTITY})


def _required_claims(
    entity_type: EntityType,
    record: StrictModel,
) -> frozenset[ClaimType]:
    if entity_type is EntityType.RELATION:
        if not isinstance(record, Relation):
            raise TypeError("relation entity must use Relation")
        return _relation_required_claims(record)
    return _REQUIRED_CLAIMS[entity_type]


def _reconciled_records(
    entity_type: EntityType,
    records: Sequence[StrictModel],
    claims: dict[str, Claim],
) -> list[StrictModel]:
    reconciled: list[StrictModel] = []
    for record in records:
        required = _required_claims(entity_type, record)
        verified_types = {
            claims[claim_id].claim_type
            for claim_id in record.claim_ids
            if claim_id in claims
            and claims[claim_id].confidence is ConfidenceLevel.A
            and claims[claim_id].status is ClaimStatus.VERIFIED
        }
        publishable = required.issubset(verified_types)
        if isinstance(record, Person):
            publishable = publishable and (
                record.by_connection is not PersonConnectionLevel.CANDIDATE
            )
        if isinstance(record, Contact):
            publishable = publishable and not record.do_not_contact
        reconciled.append(
            type(record).model_validate(
                {
                    **record.model_dump(),
                    "confidence": (
                        ConfidenceLevel.A if publishable else ConfidenceLevel.C
                    ),
                }
            )
        )
    return reconciled


def merge_registry_bundles(
    existing: RegistryBundle,
    incoming: RegistryBundle,
) -> RegistryBundle:
    """Merge by stable ID, preserve reviewed claims, and recompute confidence."""

    merged: dict[str, list[StrictModel]] = {}
    for dataset in DATASET_NAMES:
        merged[dataset] = _merge_records(
            dataset,
            getattr(existing, dataset),
            getattr(incoming, dataset),
        )

    claims = {claim.id: claim for claim in merged["claims"] if isinstance(claim, Claim)}
    entity_datasets = {
        "companies": EntityType.COMPANY,
        "legal_entities": EntityType.LEGAL_ENTITY,
        "games": EntityType.GAME,
        "people": EntityType.PERSON,
        "relations": EntityType.RELATION,
        "contacts": EntityType.CONTACT,
    }
    for dataset, entity_type in entity_datasets.items():
        merged[dataset] = _reconciled_records(
            entity_type,
            merged[dataset],
            claims,
        )
    return RegistryBundle.model_validate(merged)


__all__ = ["merge_registry_bundles"]
