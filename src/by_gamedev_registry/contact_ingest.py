"""Conservative ingestion for public company contact evidence."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, JsonValue, TypeAdapter, field_validator

from .candidate_ingest import classify_raw_source, raw_datetime_to_utc
from .models import (
    Claim,
    ClaimStatus,
    ClaimType,
    ConfidenceLevel,
    Contact,
    ContactType,
    EntityType,
    Evidence,
    RegistryBundle,
    Source,
    SourceReliability,
    StrictModel,
)
from .normalization import normalize_url, stable_id


class RawContactEvidence(StrictModel):
    exact_url: str
    title: str
    source_type: str
    reliability: Literal["primary", "reliable_secondary", "supplementary"]
    publication_date: date | datetime | None = None
    accessed_at: date | datetime
    excerpt: str

    @field_validator("excerpt")
    @classmethod
    def validate_excerpt_length(cls, value: str) -> str:
        if len(value.split()) > 25:
            raise ValueError("evidence excerpt must not exceed 25 words")
        return value


class RawContactClaim(StrictModel):
    claim_id: str
    predicate: Literal["contact_publication"]
    statement: str
    confidence: Literal["A", "B", "C"]
    evidence: list[RawContactEvidence] = Field(min_length=1)


class RawCompanyContact(StrictModel):
    company: str
    channel_type: Literal[
        "corporate_email",
        "contact_form",
        "linkedin",
        "professional_website",
    ]
    value: str
    business_purpose: str
    claims: list[RawContactClaim] = Field(min_length=1)


class RawContactBatch(StrictModel):
    batch_id: str
    accessed_at: date | datetime
    contacts: list[RawCompanyContact] = Field(min_length=1)


_CONTACT_BATCH_ADAPTER = TypeAdapter(RawContactBatch)


@dataclass(frozen=True, slots=True)
class ContactIngestReport:
    contacts: int
    claims: int
    sources: int
    reviewable_level_a_claims: int
    source_mix_blocked_claims: int
    unknown_companies: int
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, JsonValue]:
        return asdict(self)


def load_contact_batch(path: Path) -> RawContactBatch:
    """Load and strictly validate one public-company-contact batch."""

    return _CONTACT_BATCH_ADAPTER.validate_json(path.read_text(encoding="utf-8"))


def _has_level_a_mix(evidence: list[Evidence]) -> bool:
    primary_ids = {
        item.source_id
        for item in evidence
        if item.is_primary and item.reliability is SourceReliability.PRIMARY
    }
    secondary_ids = {
        item.source_id
        for item in evidence
        if item.reliability is SourceReliability.RELIABLE_SECONDARY
    }
    domains = {
        (urlsplit(item.url).hostname or "").casefold().removeprefix("www.")
        for item in evidence
    }
    return bool(primary_ids and secondary_ids and len(domains) >= 2)


def _normalize_contact_value(channel_type: str, value: str) -> str:
    if channel_type == ContactType.CORPORATE_EMAIL.value:
        return value.strip().casefold()
    return normalize_url(value)


def contact_batch_to_bundle(
    batch: RawContactBatch,
    existing: RegistryBundle,
) -> tuple[RegistryBundle, ContactIngestReport]:
    """Convert public contact evidence to C/pending records."""

    company_ids = {company.id for company in existing.companies}
    existing_sources = {
        normalize_url(source.url): source for source in existing.sources
    }
    used_sources: dict[str, Source] = {}
    contacts: list[Contact] = []
    claims: list[Claim] = []
    warnings: list[str] = []
    reviewable = 0
    blocked = 0
    unknown_companies = 0

    def source_for(raw: RawContactEvidence) -> Source:
        url = normalize_url(raw.exact_url)
        source = existing_sources.get(url) or used_sources.get(url)
        if source is None:
            source_type, reliability, _ = classify_raw_source(
                raw.source_type,
                raw.reliability,
            )
            source = Source(
                id=stable_id("source", url),
                url=url,
                title=raw.title,
                source_type=source_type,
                reliability=reliability,
                published_at=(
                    raw_datetime_to_utc(raw.publication_date)
                    if raw.publication_date is not None
                    else None
                ),
                accessed_at=raw_datetime_to_utc(raw.accessed_at),
            )
        used_sources[url] = source
        return source

    for raw_contact in batch.contacts:
        company_id = stable_id("company", raw_contact.company)
        if company_id not in company_ids:
            unknown_companies += 1
            warnings.append(f"unknown company: {raw_contact.company}")
            continue
        normalized_value = _normalize_contact_value(
            raw_contact.channel_type,
            raw_contact.value,
        )
        contact_id = stable_id(
            "contact",
            f"{company_id}|{raw_contact.channel_type}|{normalized_value}",
        )
        claim_ids: list[str] = []
        all_evidence: list[Evidence] = []
        for raw_claim in raw_contact.claims:
            evidence_items: list[Evidence] = []
            for raw_evidence in raw_claim.evidence:
                source = source_for(raw_evidence)
                evidence_source_type, evidence_reliability, is_primary = (
                    classify_raw_source(
                        raw_evidence.source_type,
                        raw_evidence.reliability,
                    )
                )
                evidence_items.append(
                    Evidence(
                        source_id=source.id,
                        url=source.url,
                        title=source.title,
                        source_type=evidence_source_type,
                        reliability=evidence_reliability,
                        published_at=source.published_at,
                        accessed_at=raw_datetime_to_utc(raw_evidence.accessed_at),
                        excerpt=raw_evidence.excerpt,
                        is_primary=is_primary
                        and evidence_reliability is SourceReliability.PRIMARY,
                    )
                )
            if raw_claim.confidence == ConfidenceLevel.A.value:
                if _has_level_a_mix(evidence_items):
                    reviewable += 1
                else:
                    blocked += 1
            claim_ids.append(raw_claim.claim_id)
            all_evidence.extend(evidence_items)
            claims.append(
                Claim(
                    id=raw_claim.claim_id,
                    subject_type=EntityType.CONTACT,
                    subject_id=contact_id,
                    claim_type=ClaimType.CONTACT_PUBLICATION,
                    predicate=raw_claim.predicate,
                    asserted_value={
                        "channel_type": raw_contact.channel_type,
                        "value": normalized_value,
                        "raw_confidence": raw_claim.confidence,
                    },
                    statement=raw_claim.statement,
                    confidence=ConfidenceLevel.C,
                    status=ClaimStatus.PENDING,
                    evidence=evidence_items,
                    created_at=max(item.accessed_at for item in evidence_items),
                )
            )
        publication = next(
            (item for item in all_evidence if item.is_primary),
            all_evidence[0],
        )
        contacts.append(
            Contact(
                id=contact_id,
                company_id=company_id,
                channel_type=ContactType(raw_contact.channel_type),
                value=normalized_value,
                business_purpose=raw_contact.business_purpose,
                verified_at=max(item.accessed_at for item in all_evidence),
                source_id=publication.source_id,
                source_url=publication.url,
                confidence=ConfidenceLevel.C,
                claim_ids=claim_ids,
            )
        )

    result = RegistryBundle(
        contacts=sorted(contacts, key=lambda item: item.id),
        claims=sorted(claims, key=lambda item: item.id),
        sources=sorted(used_sources.values(), key=lambda item: item.id),
    )
    report = ContactIngestReport(
        contacts=len(result.contacts),
        claims=len(result.claims),
        sources=len(result.sources),
        reviewable_level_a_claims=reviewable,
        source_mix_blocked_claims=blocked,
        unknown_companies=unknown_companies,
        warnings=tuple(warnings),
    )
    return result, report


__all__ = [
    "ContactIngestReport",
    "RawContactBatch",
    "RawCompanyContact",
    "contact_batch_to_bundle",
    "load_contact_batch",
]
