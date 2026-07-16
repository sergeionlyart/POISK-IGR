"""Explicit human-review records and conservative claim promotion."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, TypeAdapter, model_validator

from .bundle_merge import merge_registry_bundles
from .candidate_ingest import (
    CandidateIngestReport,
    candidate_batch_to_bundle,
    load_candidate_batch,
)
from .models import (
    Claim,
    ClaimStatus,
    ConfidenceLevel,
    HttpUrlString,
    Identifier,
    RegistryBundle,
    ShortString,
    SourceReliability,
    StrictModel,
    UTCDateTime,
)
from .normalization import normalize_url


class ReviewDecision(StrEnum):
    """Allowed outcomes of an identified claim review."""

    APPROVED = "approved"
    REJECTED = "rejected"
    NEEDS_MORE_EVIDENCE = "needs_more_evidence"


class ClaimReview(StrictModel):
    """One claim decision with the exact source URLs opened by the reviewer."""

    claim_id: Identifier
    decision: ReviewDecision
    checked_source_urls: list[HttpUrlString] = Field(default_factory=list)
    notes: ShortString

    @model_validator(mode="after")
    def validate_checked_sources(self) -> ClaimReview:
        if (
            self.decision is ReviewDecision.APPROVED
            and len(self.checked_source_urls) < 2
        ):
            raise ValueError("approved review requires at least two checked sources")
        if len(self.checked_source_urls) != len(set(self.checked_source_urls)):
            raise ValueError("checked_source_urls must be unique")
        return self


class ReviewBatch(StrictModel):
    """Review decisions bound to the exact bytes of one candidate batch."""

    id: Identifier
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    reviewer: ShortString
    reviewed_at: UTCDateTime
    claims: list[ClaimReview] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_claims(self) -> ReviewBatch:
        claim_ids = [claim.claim_id for claim in self.claims]
        if len(claim_ids) != len(set(claim_ids)):
            raise ValueError("review batch contains duplicate claim IDs")
        return self


_REVIEW_ADAPTER = TypeAdapter(ReviewBatch)


def candidate_file_sha256(path: Path) -> str:
    """Return the SHA-256 digest used to bind a review to source bytes."""

    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_review_batch(path: Path) -> ReviewBatch:
    """Load a strict review file without accessing a network."""

    return _REVIEW_ADAPTER.validate_json(path.read_text(encoding="utf-8"))


def _source_domain(url: str) -> str:
    return (urlsplit(url).hostname or "").casefold().removeprefix("www.")


def _claim_has_level_a_evidence(claim: Claim) -> bool:
    primary_ids = {
        evidence.source_id
        for evidence in claim.evidence
        if evidence.is_primary and evidence.reliability is SourceReliability.PRIMARY
    }
    secondary_ids = {
        evidence.source_id
        for evidence in claim.evidence
        if evidence.reliability is SourceReliability.RELIABLE_SECONDARY
    }
    domains = {_source_domain(evidence.url) for evidence in claim.evidence}
    return bool(primary_ids and secondary_ids and len(domains) >= 2)


def _reviewed_claim(
    claim: Claim,
    review: ClaimReview,
    batch: ReviewBatch,
) -> Claim:
    if review.decision is ReviewDecision.NEEDS_MORE_EVIDENCE:
        return claim
    if review.decision is ReviewDecision.REJECTED:
        return Claim.model_validate(
            {
                **claim.model_dump(),
                "confidence": ConfidenceLevel.C,
                "status": ClaimStatus.REJECTED,
                "reviewed_at": batch.reviewed_at,
                "reviewed_by": batch.reviewer,
            }
        )

    asserted = claim.asserted_value
    raw_confidence = (
        asserted.get("raw_confidence") if isinstance(asserted, dict) else None
    )
    if raw_confidence != ConfidenceLevel.A.value:
        raise ValueError(
            f"claim {claim.id} cannot be approved as A from raw confidence "
            f"{raw_confidence!r}"
        )
    evidence_urls = {normalize_url(item.url) for item in claim.evidence}
    checked_urls = {normalize_url(item) for item in review.checked_source_urls}
    if not evidence_urls.issubset(checked_urls):
        raise ValueError(f"claim {claim.id} review did not check every evidence URL")
    if not _claim_has_level_a_evidence(claim):
        raise ValueError(f"claim {claim.id} lacks level-A evidence mix")
    return Claim.model_validate(
        {
            **claim.model_dump(),
            "confidence": ConfidenceLevel.A,
            "status": ClaimStatus.VERIFIED,
            "reviewed_at": batch.reviewed_at,
            "reviewed_by": batch.reviewer,
        }
    )


def apply_review(
    bundle: RegistryBundle,
    review_batch: ReviewBatch,
) -> RegistryBundle:
    """Apply explicit decisions and reconcile all supported record types."""

    claims = {claim.id: claim for claim in bundle.claims}
    decisions = {review.claim_id: review for review in review_batch.claims}
    unknown_ids = set(decisions) - set(claims)
    if unknown_ids:
        raise ValueError(
            "review references unknown claims: " + ", ".join(sorted(unknown_ids))
        )

    reviewed_claims = [
        _reviewed_claim(
            claim,
            decisions[claim.id],
            review_batch,
        )
        if claim.id in decisions
        else claim
        for claim in bundle.claims
    ]
    reviewed_bundle = RegistryBundle.model_validate(
        {
            **bundle.model_dump(),
            "claims": reviewed_claims,
        }
    )
    return merge_registry_bundles(RegistryBundle(), reviewed_bundle)


def reviewed_candidate_file_to_bundle(
    candidate_path: Path,
    review_path: Path,
) -> tuple[RegistryBundle, CandidateIngestReport, ReviewBatch]:
    """Load, hash-bind, ingest, and review one candidate file."""

    review = load_review_batch(review_path)
    actual_hash = candidate_file_sha256(candidate_path)
    if review.source_sha256 != actual_hash:
        raise ValueError("review source_sha256 does not match candidate file")
    candidates = load_candidate_batch(candidate_path)
    bundle, ingest_report = candidate_batch_to_bundle(candidates)
    return apply_review(bundle, review), ingest_report, review


def count_promoted_claims(claims: Iterable[Claim]) -> int:
    """Count level-A verified claims for CLI reporting."""

    return sum(
        claim.confidence is ConfidenceLevel.A and claim.status is ClaimStatus.VERIFIED
        for claim in claims
    )


__all__ = [
    "ClaimReview",
    "ReviewBatch",
    "ReviewDecision",
    "apply_review",
    "candidate_file_sha256",
    "count_promoted_claims",
    "load_review_batch",
    "reviewed_candidate_file_to_bundle",
]
