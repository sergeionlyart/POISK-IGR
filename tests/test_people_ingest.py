"""Tests for conservative public professional-people ingestion."""

from datetime import UTC, date, datetime
from pathlib import Path

from by_gamedev_registry.database import RegistryDatabase
from by_gamedev_registry.exporter import filter_verified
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
from by_gamedev_registry.people_ingest import (
    RawCompanyRelation,
    RawGameRelation,
    RawPeopleBatch,
    RawPersonCandidate,
    RawPersonClaim,
    RawPersonEvidence,
    RawProfessionalProfile,
    people_batch_to_bundle,
)
from by_gamedev_registry.people_review import (
    PeopleClaimReview,
    PeopleReviewBatch,
    apply_people_review,
)
from by_gamedev_registry.review import (
    ClaimReview,
    ReviewBatch,
    ReviewDecision,
    apply_review,
)

NOW = datetime(2026, 7, 15, 12, 0, tzinfo=UTC)


def _evidence() -> list[RawPersonEvidence]:
    return [
        RawPersonEvidence(
            exact_url="https://studio.example/team",
            title="Official team",
            source_type="official_company",
            reliability_candidate="primary",
            accessed_at=date(2026, 7, 15),
            excerpt="Example Person is the game director in Minsk.",
        ),
        RawPersonEvidence(
            exact_url="https://industry.example/interview",
            title="Independent interview",
            source_type="independent_media_interview",
            reliability_candidate="reliable_secondary",
            accessed_at=date(2026, 7, 15),
            excerpt="The director describes sustained professional work in Belarus.",
        ),
    ]


def _existing_company() -> Company:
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


def _batch() -> RawPeopleBatch:
    return RawPeopleBatch(
        batch_id="people-example",
        accessed_at=date(2026, 7, 15),
        scope="Synthetic public professional fixture",
        methodology={},
        candidates=[
            RawPersonCandidate(
                canonical_name="Example Person",
                public_role="Game director",
                overall_confidence="A",
                connection_level="strong_connection",
                company_relations=[
                    RawCompanyRelation(
                        company="Example Studio",
                        role="game director",
                        period="since 2024",
                        claim_ids=["person-role", "person-belarus"],
                    )
                ],
                game_relations=[
                    RawGameRelation(
                        game="Example Game",
                        role="game director",
                        claim_ids=["person-role"],
                    )
                ],
                claims=[
                    RawPersonClaim(
                        claim_id="person-role",
                        predicate="professional_role",
                        statement="Example Person is the studio's game director.",
                        confidence="A",
                        evidence=_evidence(),
                    ),
                    RawPersonClaim(
                        claim_id="person-belarus",
                        predicate="belarus_connection",
                        statement="Example Person has sustained work in Belarus.",
                        confidence="A",
                        evidence=_evidence(),
                    ),
                ],
                public_professional_profiles=[
                    RawProfessionalProfile(
                        url="https://www.linkedin.com/in/example-person",
                        type="public_professional_profile",
                        note="Public professional profile",
                    )
                ],
            )
        ],
    )


def test_people_are_staged_as_c_with_derived_relations() -> None:
    company = _existing_company()
    bundle, report = people_batch_to_bundle(
        _batch(),
        RegistryBundle(companies=[company]),
    )

    assert bundle.people[0].confidence is ConfidenceLevel.C
    assert len(bundle.relations) == 2
    assert report.person_claims == 2
    assert report.derived_relation_claims == 2
    assert report.reviewable_level_a_claims == 2
    assert report.warnings == ()


def test_evidence_uses_claim_context_when_source_already_exists() -> None:
    source = Source(
        id=stable_id("source", "https://studio.example/team"),
        url="https://studio.example/team",
        title="Existing source default",
        source_type=SourceType.INDUSTRY_MEDIA,
        reliability=SourceReliability.RELIABLE_SECONDARY,
        accessed_at=NOW,
    )
    bundle, report = people_batch_to_bundle(
        _batch(),
        RegistryBundle(companies=[_existing_company()], sources=[source]),
    )

    official_evidence = bundle.claims[0].evidence[0]
    assert official_evidence.source_id == source.id
    assert official_evidence.source_type is SourceType.OFFICIAL_WEBSITE
    assert official_evidence.reliability is SourceReliability.PRIMARY
    assert official_evidence.is_primary
    assert report.reviewable_level_a_claims == 2


def test_direct_interview_can_be_primary_in_claim_context() -> None:
    batch = _batch()
    direct_interview = RawPersonEvidence(
        exact_url="https://studio.example/team",
        title="Direct interview",
        source_type="independent_media_interview",
        reliability_candidate="primary_interview",
        accessed_at=date(2026, 7, 15),
        excerpt="Example Person directly describes leading the game studio.",
    )
    for claim in batch.candidates[0].claims:
        claim.evidence[0] = direct_interview

    bundle, report = people_batch_to_bundle(
        batch,
        RegistryBundle(companies=[_existing_company()]),
    )

    primary_evidence = bundle.claims[0].evidence[0]
    assert primary_evidence.source_type is SourceType.FOUNDER_INTERVIEW
    assert primary_evidence.reliability is SourceReliability.PRIMARY
    assert primary_evidence.is_primary
    assert report.reviewable_level_a_claims == 2


def test_people_bundle_imports_against_existing_company(tmp_path: Path) -> None:
    company = _existing_company()
    bundle, _ = people_batch_to_bundle(
        _batch(),
        RegistryBundle(companies=[company]),
    )

    with RegistryDatabase(tmp_path / "registry.sqlite") as database:
        database.import_bundle(RegistryBundle(companies=[company]))
        database.import_bundle(bundle)

        assert database.integrity_check()
        assert database.counts()["people"] == 1
        assert database.counts()["relations"] == 2


def test_independent_review_promotes_complete_person_only() -> None:
    bundle, _ = people_batch_to_bundle(
        _batch(),
        RegistryBundle(companies=[_existing_company()]),
    )
    person_claims = [
        claim for claim in bundle.claims if claim.subject_id == bundle.people[0].id
    ]
    review = PeopleReviewBatch(
        id="people-review-one",
        source_sha256="a" * 64,
        reviewer="independent-reviewer",
        reviewed_at=NOW,
        claims=[
            PeopleClaimReview(
                person="Example Person",
                claim_id=claim.id,
                decision=ReviewDecision.APPROVED,
                final_confidence="A",
                checked_source_urls=[
                    "https://studio.example/team",
                    "https://industry.example/interview",
                ],
                notes="Both exact pages directly support this person claim.",
            )
            for claim in person_claims
        ],
    )

    reviewed, report = apply_people_review(bundle, review)

    assert reviewed.people[0].confidence is ConfidenceLevel.A
    assert report.promoted_claims == 2
    assert report.promoted_people == 1
    assert len(filter_verified(reviewed).people) == 1


def test_relation_claims_require_separate_review() -> None:
    bundle, _ = people_batch_to_bundle(
        _batch(),
        RegistryBundle(companies=[_existing_company()]),
    )
    relation_claims = [
        claim
        for claim in bundle.claims
        if claim.subject_id in {relation.id for relation in bundle.relations}
    ]
    review = ReviewBatch(
        id="people-relation-review-one",
        source_sha256="a" * 64,
        reviewer="relation-reviewer",
        reviewed_at=NOW,
        claims=[
            ClaimReview(
                claim_id=claim.id,
                decision=ReviewDecision.APPROVED,
                checked_source_urls=[
                    "https://studio.example/team",
                    "https://industry.example/interview",
                ],
                notes="Both pages directly support the stated relation.",
            )
            for claim in relation_claims
        ],
    )

    reviewed = apply_review(bundle, review)

    assert len(relation_claims) == 2
    assert all(
        relation.confidence is ConfidenceLevel.A for relation in reviewed.relations
    )
