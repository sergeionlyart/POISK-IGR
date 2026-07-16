"""Tests for claim-bound independent second review."""

from datetime import UTC, datetime

import pytest

from by_gamedev_registry.models import (
    Claim,
    ClaimStatus,
    ClaimType,
    ConfidenceLevel,
    EntityType,
    Evidence,
    RegistryBundle,
    SourceReliability,
    SourceType,
)
from by_gamedev_registry.rereview import (
    IndependentClaimReview,
    IndependentReviewBatch,
    apply_independent_review,
    claim_sha256,
)
from by_gamedev_registry.review import ReviewDecision

NOW = datetime(2026, 7, 15, 12, 0, tzinfo=UTC)
LATER = datetime(2026, 7, 15, 13, 0, tzinfo=UTC)
URLS = ["https://studio.example/game", "https://media.example/game"]


def _claim() -> Claim:
    evidence = [
        Evidence(
            source_id="source-primary",
            url=URLS[0],
            title="Official game page",
            source_type=SourceType.OFFICIAL_WEBSITE,
            reliability=SourceReliability.PRIMARY,
            accessed_at=NOW,
            excerpt="The official page identifies Example Game.",
            is_primary=True,
        ),
        Evidence(
            source_id="source-secondary",
            url=URLS[1],
            title="Independent game profile",
            source_type=SourceType.INDUSTRY_MEDIA,
            reliability=SourceReliability.RELIABLE_SECONDARY,
            accessed_at=NOW,
            excerpt="The independent profile identifies Example Game.",
            is_primary=False,
        ),
    ]
    return Claim(
        id="claim-game-identity",
        subject_type=EntityType.GAME,
        subject_id="game-example",
        claim_type=ClaimType.IDENTITY,
        predicate="game_identity",
        statement="Example Game is an identifiable released title.",
        confidence=ConfidenceLevel.A,
        status=ClaimStatus.VERIFIED,
        evidence=evidence,
        created_at=NOW,
        reviewed_at=NOW,
        reviewed_by="first-reviewer",
    )


def _batch(claim: Claim, *, fingerprint: str | None = None) -> IndependentReviewBatch:
    return IndependentReviewBatch(
        id="rereview-example",
        reviewer="second-reviewer",
        reviewed_at=LATER,
        claims=[
            IndependentClaimReview(
                claim_id=claim.id,
                claim_sha256=fingerprint or claim_sha256(claim),
                decision=ReviewDecision.APPROVED,
                checked_source_urls=URLS,
                notes="Both exact evidence pages still support the claim.",
            )
        ],
    )


def test_independent_review_records_second_reviewer() -> None:
    claim = _claim()

    reviewed, report = apply_independent_review(
        RegistryBundle(claims=[claim]),
        _batch(claim),
    )

    assert reviewed.claims[0].independent_reviewed_by == "second-reviewer"
    assert report.approved == 1
    assert report.updated_claims == 1


def test_independent_review_rejects_changed_claim() -> None:
    claim = _claim()

    with pytest.raises(ValueError, match="claim_sha256 mismatch"):
        apply_independent_review(
            RegistryBundle(claims=[claim]),
            _batch(claim, fingerprint="0" * 64),
        )


def test_independent_reviewer_must_differ() -> None:
    claim = _claim()
    batch = _batch(claim).model_copy(update={"reviewer": "first-reviewer"})

    with pytest.raises(ValueError, match="matches first reviewer"):
        apply_independent_review(RegistryBundle(claims=[claim]), batch)
