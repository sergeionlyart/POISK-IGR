"""Tests for explicit, hash-bound candidate review and promotion."""

from datetime import UTC, date, datetime
from typing import Literal

import pytest

from by_gamedev_registry.bundle_merge import merge_registry_bundles
from by_gamedev_registry.candidate_ingest import (
    RawClaim,
    RawCompany,
    RawEvidence,
    candidate_batch_to_bundle,
)
from by_gamedev_registry.exporter import filter_verified
from by_gamedev_registry.models import ConfidenceLevel
from by_gamedev_registry.review import (
    ClaimReview,
    ReviewBatch,
    ReviewDecision,
    apply_review,
)

REVIEWED_AT = datetime(2026, 7, 15, 12, 0, tzinfo=UTC)
OFFICIAL_URL = "https://studio.example/about"
SECONDARY_URL = "https://industry.example/profile"


def _evidence() -> list[RawEvidence]:
    return [
        RawEvidence(
            exact_url=OFFICIAL_URL,
            title="Studio history",
            source_type="official_company",
            accessed_at=date(2026, 7, 15),
            excerpt="The studio was founded and develops games in Minsk.",
        ),
        RawEvidence(
            exact_url=SECONDARY_URL,
            title="Independent studio profile",
            source_type="independent_media",
            accessed_at=date(2026, 7, 15),
            excerpt="The Belarus game developer remains active.",
        ),
    ]


def _candidate(
    *,
    confidence: Literal["A", "B", "C"] = "A",
) -> RawCompany:
    claims = [
        RawClaim(
            predicate=predicate,
            statement=statement,
            confidence=confidence,
            evidence=_evidence(),
        )
        for predicate, statement in (
            (
                "belarus_connection",
                "The company has a directly documented Belarus connection.",
            ),
            (
                "game_development_relevance",
                "The company directly develops video games.",
            ),
            ("current_status", "The company is currently active."),
        )
    ]
    return RawCompany(
        canonical_name="Reviewed Studio",
        connection_category="belarus_based_studio",
        company_type="game_developer",
        status="active",
        official_url="https://studio.example/",
        claims=claims,
    )


def _review_for_claims(claim_ids: list[str]) -> ReviewBatch:
    return ReviewBatch(
        id="review-batch-one",
        source_sha256="a" * 64,
        reviewer="independent-reviewer",
        reviewed_at=REVIEWED_AT,
        claims=[
            ClaimReview(
                claim_id=claim_id,
                decision=ReviewDecision.APPROVED,
                checked_source_urls=[OFFICIAL_URL, SECONDARY_URL],
                notes="Both exact sources directly support the atomic claim.",
            )
            for claim_id in claim_ids
        ],
    )


def test_all_required_approved_claims_promote_company() -> None:
    bundle, _ = candidate_batch_to_bundle([_candidate()])
    reviewed = apply_review(
        bundle,
        _review_for_claims([claim.id for claim in bundle.claims]),
    )

    assert reviewed.companies[0].confidence is ConfidenceLevel.A
    assert all(claim.confidence is ConfidenceLevel.A for claim in reviewed.claims)
    assert len(filter_verified(reviewed).companies) == 1


def test_review_must_open_every_evidence_url() -> None:
    bundle, _ = candidate_batch_to_bundle([_candidate()])
    claim = bundle.claims[0]
    review = ReviewBatch(
        id="review-batch-one",
        source_sha256="a" * 64,
        reviewer="independent-reviewer",
        reviewed_at=REVIEWED_AT,
        claims=[
            ClaimReview(
                claim_id=claim.id,
                decision=ReviewDecision.APPROVED,
                checked_source_urls=[OFFICIAL_URL, "https://other.example/page"],
                notes="One recorded source was not actually checked.",
            )
        ],
    )

    with pytest.raises(ValueError, match="did not check every evidence URL"):
        apply_review(bundle, review)


def test_raw_b_claim_cannot_be_promoted_to_a() -> None:
    bundle, _ = candidate_batch_to_bundle([_candidate(confidence="B")])
    review = _review_for_claims([bundle.claims[0].id])

    with pytest.raises(ValueError, match="raw confidence"):
        apply_review(bundle, review)


def test_enrichment_claim_ids_merge_and_promote_complete_company() -> None:
    candidate = _candidate()
    base_candidate = candidate.model_copy(update={"claims": candidate.claims[:2]})
    status_candidate = candidate.model_copy(update={"claims": candidate.claims[2:]})
    base_bundle, _ = candidate_batch_to_bundle([base_candidate])
    status_bundle, _ = candidate_batch_to_bundle([status_candidate])
    reviewed_base = apply_review(
        base_bundle,
        _review_for_claims([claim.id for claim in base_bundle.claims]),
    )
    reviewed_status = apply_review(
        status_bundle,
        _review_for_claims([claim.id for claim in status_bundle.claims]),
    )

    merged = merge_registry_bundles(reviewed_base, reviewed_status)

    assert len(merged.companies[0].claim_ids) == 3
    assert merged.companies[0].confidence is ConfidenceLevel.A
    assert len(filter_verified(merged).companies) == 1


def test_unreviewed_replay_does_not_downgrade_verified_claims() -> None:
    raw_bundle, _ = candidate_batch_to_bundle([_candidate()])
    reviewed = apply_review(
        raw_bundle,
        _review_for_claims([claim.id for claim in raw_bundle.claims]),
    )

    replayed = merge_registry_bundles(reviewed, raw_bundle)

    assert replayed.companies[0].confidence is ConfidenceLevel.A
    assert all(claim.confidence is ConfidenceLevel.A for claim in replayed.claims)


def test_unreviewed_replay_cannot_replace_published_record_fields() -> None:
    raw_bundle, _ = candidate_batch_to_bundle([_candidate()])
    reviewed = apply_review(
        raw_bundle,
        _review_for_claims([claim.id for claim in raw_bundle.claims]),
    )
    replay_company = raw_bundle.companies[0].model_copy(
        update={"name": "Unreviewed replacement name"}
    )
    replay_bundle = raw_bundle.model_copy(update={"companies": [replay_company]})

    merged = merge_registry_bundles(reviewed, replay_bundle)

    assert merged.companies[0].name == "Reviewed Studio"
    assert merged.companies[0].confidence is ConfidenceLevel.A
