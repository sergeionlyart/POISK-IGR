"""Tests for safe research-candidate ingestion."""

from datetime import date

from by_gamedev_registry.candidate_ingest import (
    RawClaim,
    RawCompany,
    RawContact,
    RawEvidence,
    RawGame,
    candidate_batch_to_bundle,
)
from by_gamedev_registry.models import (
    ClaimStatus,
    CompanyStatus,
    ConfidenceLevel,
    ContactType,
    SourceReliability,
)


def _candidate(*, contact_value: str = "business@example.games") -> RawCompany:
    return RawCompany(
        canonical_name="Example Games",
        aliases=["Example Studio"],
        connection_category="belarus_based_studio",
        company_type="mobile_game_developer",
        status="active",
        official_url="https://example.games/",
        claims=[
            RawClaim(
                predicate="belarus_connection",
                statement="The studio publicly states that it is based in Belarus.",
                confidence="A",
                evidence=[
                    RawEvidence(
                        exact_url="https://example.games/about",
                        title="About Example Games",
                        source_type="official_company",
                        publication_date=None,
                        accessed_at=date(2026, 7, 15),
                        excerpt="A game studio based in Belarus.",
                    ),
                    RawEvidence(
                        exact_url="https://media.example/report",
                        title="Example Games profile",
                        source_type="independent_media",
                        publication_date=date(2025, 1, 2),
                        accessed_at=date(2026, 7, 15),
                        excerpt="The Belarus-based developer makes mobile games.",
                    ),
                ],
            )
        ],
        games=[
            RawGame(
                name="Example Quest",
                role="developer",
                url="https://example.games/quest",
            )
        ],
        contacts=[
            RawContact(
                type="corporate_email",
                value=contact_value,
                source_url="https://example.games/contact",
            )
        ],
    )


def test_raw_a_claim_is_downgraded_until_review() -> None:
    bundle, report = candidate_batch_to_bundle([_candidate()])

    assert bundle.companies[0].confidence is ConfidenceLevel.C
    assert bundle.claims[0].confidence is ConfidenceLevel.C
    assert bundle.claims[0].status is ClaimStatus.PENDING
    assert bundle.claims[0].asserted_value["raw_confidence"] == "A"
    assert report.downgraded_claims == 1
    assert len(bundle.games) == 1
    assert len(bundle.relations) == 1
    assert bundle.contacts[0].channel_type is ContactType.CORPORATE_EMAIL
    assert {source.reliability for source in bundle.sources} >= {
        SourceReliability.PRIMARY,
        SourceReliability.RELIABLE_SECONDARY,
    }


def test_unsafe_consumer_email_is_not_ingested() -> None:
    bundle, report = candidate_batch_to_bundle(
        [_candidate(contact_value="person@gmail.com")]
    )

    assert bundle.contacts == []
    assert len(report.warnings) == 1
    assert "ignored" in report.warnings[0]


def test_configured_platform_case_study_keeps_secondary_reliability() -> None:
    candidate = _candidate()
    evidence = (
        candidate.claims[0]
        .evidence[1]
        .model_copy(
            update={
                "source_type": "independent_platform_case_study",
                "reliability": "reliable_secondary",
            }
        )
    )
    candidate.claims[0].evidence[1] = evidence

    bundle, report = candidate_batch_to_bundle([candidate])

    assert SourceReliability.RELIABLE_SECONDARY in {
        source.reliability for source in bundle.sources
    }
    assert report.reviewable_level_a_claims == 1


def test_inactive_status_is_not_misclassified_as_active() -> None:
    candidate = _candidate().model_copy(update={"status": "inactive"})

    bundle, _ = candidate_batch_to_bundle([candidate])

    assert bundle.companies[0].status is CompanyStatus.INACTIVE
