"""Tests for conservative public-contact ingestion and review."""

from datetime import UTC, date, datetime

import pytest

from by_gamedev_registry.contact_ingest import (
    RawCompanyContact,
    RawContactBatch,
    RawContactClaim,
    RawContactEvidence,
    contact_batch_to_bundle,
)
from by_gamedev_registry.models import (
    Company,
    CompanyConnectionType,
    CompanyStatus,
    CompanyType,
    ConfidenceLevel,
    RegistryBundle,
    Source,
    SourceReliability,
    SourceType,
)
from by_gamedev_registry.normalization import stable_id
from by_gamedev_registry.review import (
    ClaimReview,
    ReviewBatch,
    ReviewDecision,
    apply_review,
)

NOW = datetime(2026, 7, 15, 12, 0, tzinfo=UTC)
URLS = ["https://studio.example/contact", "https://directory.example/studio"]


def _company() -> Company:
    return Company(
        id=stable_id("company", "Example Studio"),
        name="Example Studio",
        company_type=CompanyType.GAME_DEVELOPER,
        status=CompanyStatus.ACTIVE,
        by_connection=CompanyConnectionType.BY_BASED,
        confidence=ConfidenceLevel.C,
        created_at=NOW,
        updated_at=NOW,
    )


def _batch(value: str = "business@studio.example") -> RawContactBatch:
    evidence = [
        RawContactEvidence(
            exact_url=URLS[0],
            title="Official contact page",
            source_type="official_company",
            reliability="primary",
            accessed_at=date(2026, 7, 15),
            excerpt="Business inquiries may use business@studio.example.",
        ),
        RawContactEvidence(
            exact_url=URLS[1],
            title="Independent company directory",
            source_type="industry_database",
            reliability="reliable_secondary",
            accessed_at=date(2026, 7, 15),
            excerpt="The company directory lists business@studio.example.",
        ),
    ]
    return RawContactBatch(
        batch_id="contacts-example",
        accessed_at=date(2026, 7, 15),
        contacts=[
            RawCompanyContact(
                company="Example Studio",
                channel_type="corporate_email",
                value=value,
                business_purpose="business inquiries",
                claims=[
                    RawContactClaim(
                        claim_id="contact-example-publication",
                        predicate="contact_publication",
                        statement="The company publicly lists this business email.",
                        confidence="A",
                        evidence=evidence,
                    )
                ],
            )
        ],
    )


def test_contact_stages_as_c_then_promotes_after_review() -> None:
    bundle, report = contact_batch_to_bundle(
        _batch(),
        RegistryBundle(companies=[_company()]),
    )
    review = ReviewBatch(
        id="contact-review-example",
        source_sha256="a" * 64,
        reviewer="independent-reviewer",
        reviewed_at=NOW,
        claims=[
            ClaimReview(
                claim_id=bundle.claims[0].id,
                decision=ReviewDecision.APPROVED,
                checked_source_urls=URLS,
                notes="Both sources visibly publish the same channel.",
            )
        ],
    )

    reviewed = apply_review(bundle, review)

    assert report.reviewable_level_a_claims == 1
    assert bundle.contacts[0].confidence is ConfidenceLevel.C
    assert reviewed.contacts[0].confidence is ConfidenceLevel.A


def test_personal_provider_email_is_rejected() -> None:
    with pytest.raises(ValueError, match="public business-domain email"):
        contact_batch_to_bundle(
            _batch("person@gmail.com"),
            RegistryBundle(companies=[_company()]),
        )


def test_contact_evidence_uses_claim_context_for_existing_source() -> None:
    source = Source(
        id=stable_id("source", URLS[0]),
        url=URLS[0],
        title="Existing source default",
        source_type=SourceType.INDUSTRY_MEDIA,
        reliability=SourceReliability.RELIABLE_SECONDARY,
        accessed_at=NOW,
    )
    bundle, report = contact_batch_to_bundle(
        _batch(),
        RegistryBundle(companies=[_company()], sources=[source]),
    )

    official_evidence = bundle.claims[0].evidence[0]
    assert official_evidence.source_id == source.id
    assert official_evidence.source_type is SourceType.OFFICIAL_WEBSITE
    assert official_evidence.reliability is SourceReliability.PRIMARY
    assert official_evidence.is_primary
    assert report.reviewable_level_a_claims == 1
