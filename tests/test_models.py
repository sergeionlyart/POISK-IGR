"""Validation tests for registry models."""

import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from by_gamedev_registry.models import (
    Claim,
    ClaimStatus,
    ClaimType,
    Company,
    CompanyConnectionType,
    CompanyStatus,
    CompanyType,
    ConfidenceLevel,
    Contact,
    ContactType,
    EntityType,
    Evidence,
    MergeDecision,
    MergeLog,
    RegistryBundle,
    Source,
    SourceReliability,
    SourceType,
)

NOW = datetime(2026, 7, 15, 10, 0, tzinfo=UTC)
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _source(
    source_id: str,
    reliability: SourceReliability,
    *,
    domain: str = "example.com",
) -> Source:
    return Source(
        id=source_id,
        url=f"https://{domain}/{source_id}",
        title=f"Source {source_id}",
        source_type=SourceType.OFFICIAL_WEBSITE,
        reliability=reliability,
        accessed_at=NOW,
    )


def test_checked_in_registry_schema_matches_models() -> None:
    checked_in = json.loads(
        (PROJECT_ROOT / "schemas" / "registry_bundle.schema.json").read_text(
            encoding="utf-8"
        )
    )

    assert checked_in == RegistryBundle.model_json_schema(mode="serialization")


def _evidence(
    source: Source,
    *,
    primary: bool = False,
) -> Evidence:
    return Evidence(
        source_id=source.id,
        url=source.url,
        title=source.title,
        source_type=source.source_type,
        reliability=source.reliability,
        accessed_at=NOW,
        excerpt="A short, directly supporting public excerpt.",
        is_primary=primary,
    )


def _company(**changes: object) -> Company:
    data: dict[str, object] = {
        "id": "company-1",
        "name": "Example Games",
        "company_type": CompanyType.GAME_DEVELOPER,
        "status": CompanyStatus.ACTIVE,
        "by_connection": CompanyConnectionType.BY_BASED,
        "confidence": ConfidenceLevel.A,
        "created_at": NOW,
        "updated_at": NOW,
    }
    data.update(changes)
    return Company.model_validate(data)


def _verified_claim(**changes: object) -> Claim:
    primary = _source("source-primary", SourceReliability.PRIMARY)
    secondary = _source(
        "source-secondary",
        SourceReliability.RELIABLE_SECONDARY,
        domain="independent.example",
    )
    data: dict[str, object] = {
        "id": "claim-1",
        "subject_type": EntityType.COMPANY,
        "subject_id": "company-1",
        "claim_type": ClaimType.BY_CONNECTION,
        "predicate": "by_connection",
        "asserted_value": "BY-based",
        "statement": "The company operates a game-development team in Belarus.",
        "confidence": ConfidenceLevel.A,
        "status": ClaimStatus.VERIFIED,
        "evidence": [
            _evidence(primary, primary=True),
            _evidence(secondary),
        ],
        "created_at": NOW,
        "reviewed_at": NOW + timedelta(hours=1),
        "reviewed_by": "qa-reviewer",
    }
    data.update(changes)
    return Claim.model_validate(data)


def test_extra_fields_and_unknown_enums_are_rejected() -> None:
    with pytest.raises(ValidationError):
        _company(secret_note="not part of the schema")
    with pytest.raises(ValidationError):
        _company(company_type="unclassified")


def test_datetimes_require_offsets_and_are_normalized_to_utc() -> None:
    with pytest.raises(ValidationError, match="UTC offset"):
        _company(created_at=datetime(2026, 7, 15, 10, 0))

    plus_two = timezone(timedelta(hours=2))
    company = _company(
        created_at=datetime(2026, 7, 15, 12, 0, tzinfo=plus_two),
    )
    assert company.created_at == NOW
    assert company.created_at.tzinfo is UTC


def test_only_allowlisted_public_contact_channels_are_accepted() -> None:
    contact = Contact(
        id="contact-1",
        company_id="company-1",
        channel_type=ContactType.CORPORATE_EMAIL,
        value="Business@Example.com",
        business_purpose="Business enquiries",
        verified_at=NOW,
        source_id="source-primary",
        source_url="https://example.com/contact",
        confidence=ConfidenceLevel.A,
    )
    assert contact.value == "business@example.com"

    with pytest.raises(ValidationError):
        Contact.model_validate(
            {
                **contact.model_dump(),
                "channel_type": "phone",
                "value": "+375291234567",
            }
        )
    with pytest.raises(ValidationError, match="linkedin.com"):
        Contact.model_validate(
            {
                **contact.model_dump(),
                "channel_type": ContactType.LINKEDIN,
                "value": "https://profiles.example/person",
            }
        )
    with pytest.raises(ValidationError, match="business-domain"):
        Contact.model_validate(
            {
                **contact.model_dump(),
                "value": "studio@gmail.com",
            }
        )


def test_sources_must_be_public_http_sources() -> None:
    with pytest.raises(ValidationError):
        Source.model_validate(
            {
                **_source("source-1", SourceReliability.PRIMARY).model_dump(),
                "is_public": False,
            }
        )
    with pytest.raises(ValidationError, match="HTTP"):
        Source(
            id="source-2",
            url="file:///private/source.html",
            title="Private file",
            source_type=SourceType.OTHER_PUBLIC,
            reliability=SourceReliability.SUPPLEMENTARY,
            accessed_at=NOW,
        )
    with pytest.raises(ValidationError, match="data-broker"):
        Source(
            id="source-broker",
            url="https://zoominfo.com/company/example",
            title="Broker profile",
            source_type=SourceType.OTHER_PUBLIC,
            reliability=SourceReliability.SUPPLEMENTARY,
            accessed_at=NOW,
        )


def test_level_a_requires_primary_and_independent_secondary_evidence() -> None:
    claim = _verified_claim()
    assert claim.predicate == "by_connection"
    assert claim.asserted_value == "BY-based"

    with pytest.raises(ValidationError, match="primary and reliable-secondary"):
        _verified_claim(evidence=[claim.evidence[0]])
    with pytest.raises(ValidationError, match="unique primary"):
        _verified_claim(
            evidence=[
                claim.evidence[0],
                claim.evidence[0].model_copy(
                    update={
                        "reliability": SourceReliability.RELIABLE_SECONDARY,
                        "is_primary": False,
                    }
                ),
            ]
        )


def test_independent_review_must_be_later_and_use_another_reviewer() -> None:
    with pytest.raises(ValidationError, match="must differ"):
        _verified_claim(
            independent_reviewed_at=NOW + timedelta(hours=2),
            independent_reviewed_by="QA-REVIEWER",
        )
    with pytest.raises(ValidationError, match="must not predate"):
        _verified_claim(
            independent_reviewed_at=NOW + timedelta(minutes=30),
            independent_reviewed_by="second-reviewer",
        )
    with pytest.raises(ValidationError, match="conflicted claims require"):
        Claim(
            id="claim-conflict",
            subject_type=EntityType.COMPANY,
            subject_id="company-1",
            claim_type=ClaimType.STATUS,
            predicate="status",
            statement="Sources disagree about status.",
            confidence=ConfidenceLevel.B,
            status=ClaimStatus.CONFLICTED,
            evidence=[_verified_claim().evidence[0]],
            created_at=NOW,
        )


def test_approved_merge_requires_identified_manual_review() -> None:
    with pytest.raises(ValidationError, match="manual review"):
        MergeLog(
            id="merge-1",
            entity_type=EntityType.COMPANY,
            duplicate_id="company-old",
            canonical_id="company-1",
            decision=MergeDecision.APPROVED,
            reason="Matching official registration number.",
            decided_at=NOW,
        )


def test_registry_bundle_rejects_duplicate_ids_per_dataset() -> None:
    company = _company()
    with pytest.raises(ValidationError, match="duplicate IDs in companies"):
        RegistryBundle(companies=[company, company])
