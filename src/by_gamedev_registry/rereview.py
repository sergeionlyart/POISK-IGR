"""Independent second review for already verified claims."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from pydantic import Field, JsonValue, TypeAdapter, model_validator

from .models import (
    Claim,
    ClaimStatus,
    ConfidenceLevel,
    HttpUrlString,
    Identifier,
    NonEmptyString,
    RegistryBundle,
    ShortString,
    StrictModel,
    UTCDateTime,
)
from .normalization import normalize_url
from .review import ReviewDecision


def claim_sha256(claim: Claim) -> str:
    """Fingerprint claim content before any independent-review metadata."""

    payload = claim.model_dump(mode="json")
    payload["independent_reviewed_at"] = None
    payload["independent_reviewed_by"] = None
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class IndependentClaimReview(StrictModel):
    claim_id: Identifier
    claim_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    decision: ReviewDecision
    checked_source_urls: list[HttpUrlString] = Field(default_factory=list)
    notes: NonEmptyString

    @model_validator(mode="after")
    def validate_sources(self) -> IndependentClaimReview:
        if self.decision is not ReviewDecision.NEEDS_MORE_EVIDENCE and not (
            self.checked_source_urls
        ):
            raise ValueError("completed independent review requires checked sources")
        if len(self.checked_source_urls) != len(set(self.checked_source_urls)):
            raise ValueError("checked_source_urls must be unique")
        return self


class IndependentReviewBatch(StrictModel):
    id: Identifier
    reviewer: ShortString
    reviewed_at: UTCDateTime
    claims: list[IndependentClaimReview] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_claims(self) -> IndependentReviewBatch:
        claim_ids = [claim.claim_id for claim in self.claims]
        if len(claim_ids) != len(set(claim_ids)):
            raise ValueError("independent review contains duplicate claim IDs")
        return self


_INDEPENDENT_REVIEW_ADAPTER = TypeAdapter(IndependentReviewBatch)


@dataclass(frozen=True, slots=True)
class IndependentReviewReport:
    approved: int
    rejected: int
    needs_more_evidence: int
    updated_claims: int

    def to_dict(self) -> dict[str, JsonValue]:
        return asdict(self)


def load_independent_review(path: Path) -> IndependentReviewBatch:
    """Load a strict second-review decision file."""

    return _INDEPENDENT_REVIEW_ADAPTER.validate_json(path.read_text(encoding="utf-8"))


def _validate_review(
    claim: Claim,
    review: IndependentClaimReview,
    batch: IndependentReviewBatch,
) -> None:
    if claim_sha256(claim) != review.claim_sha256:
        raise ValueError(f"claim_sha256 mismatch for {claim.id}")
    if (
        claim.confidence is not ConfidenceLevel.A
        or claim.status is not ClaimStatus.VERIFIED
    ):
        raise ValueError(f"claim {claim.id} is not a verified level-A claim")
    if claim.reviewed_by is None:
        raise ValueError(f"claim {claim.id} has no initial reviewer")
    if claim.reviewed_by.casefold() == batch.reviewer.casefold():
        raise ValueError(
            f"claim {claim.id} independent reviewer matches first reviewer"
        )
    evidence_urls = {normalize_url(item.url) for item in claim.evidence}
    checked_urls = {normalize_url(item) for item in review.checked_source_urls}
    if review.decision is not ReviewDecision.NEEDS_MORE_EVIDENCE and not (
        evidence_urls.issubset(checked_urls)
    ):
        raise ValueError(f"claim {claim.id} second review missed evidence URLs")


def apply_independent_review(
    bundle: RegistryBundle,
    batch: IndependentReviewBatch,
) -> tuple[RegistryBundle, IndependentReviewReport]:
    """Apply independent decisions to exact verified claims."""

    reviews = {review.claim_id: review for review in batch.claims}
    claims_by_id = {claim.id: claim for claim in bundle.claims}
    unknown_ids = set(reviews) - set(claims_by_id)
    if unknown_ids:
        raise ValueError(
            "independent review references unknown claims: "
            + ", ".join(sorted(unknown_ids))
        )

    updated: list[Claim] = []
    updated_claims = 0
    for claim in bundle.claims:
        review = reviews.get(claim.id)
        if review is None:
            updated.append(claim)
            continue
        _validate_review(claim, review, batch)
        if review.decision is ReviewDecision.NEEDS_MORE_EVIDENCE:
            updated.append(claim)
            continue
        updated_claims += 1
        updated.append(
            Claim.model_validate(
                {
                    **claim.model_dump(),
                    "confidence": (
                        ConfidenceLevel.A
                        if review.decision is ReviewDecision.APPROVED
                        else ConfidenceLevel.C
                    ),
                    "status": (
                        ClaimStatus.VERIFIED
                        if review.decision is ReviewDecision.APPROVED
                        else ClaimStatus.CONFLICTED
                    ),
                    "independent_reviewed_at": batch.reviewed_at,
                    "independent_reviewed_by": batch.reviewer,
                }
            )
        )

    result = RegistryBundle.model_validate({**bundle.model_dump(), "claims": updated})
    report = IndependentReviewReport(
        approved=sum(
            review.decision is ReviewDecision.APPROVED for review in batch.claims
        ),
        rejected=sum(
            review.decision is ReviewDecision.REJECTED for review in batch.claims
        ),
        needs_more_evidence=sum(
            review.decision is ReviewDecision.NEEDS_MORE_EVIDENCE
            for review in batch.claims
        ),
        updated_claims=updated_claims,
    )
    return result, report


__all__ = [
    "IndependentClaimReview",
    "IndependentReviewBatch",
    "IndependentReviewReport",
    "apply_independent_review",
    "claim_sha256",
    "load_independent_review",
]
