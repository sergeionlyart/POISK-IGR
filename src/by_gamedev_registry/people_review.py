"""Hash-bound independent review for people candidate batches."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, JsonValue, TypeAdapter, model_validator

from .models import (
    Claim,
    ClaimStatus,
    ClaimType,
    ConfidenceLevel,
    HttpUrlString,
    Identifier,
    NonEmptyString,
    Person,
    PersonConnectionLevel,
    RegistryBundle,
    ShortString,
    SourceReliability,
    StrictModel,
    UTCDateTime,
)
from .normalization import normalize_url
from .people_ingest import (
    PeopleIngestReport,
    load_people_batch,
    people_batch_to_bundle,
)
from .review import ReviewDecision, candidate_file_sha256


class PeopleClaimReview(StrictModel):
    person: ShortString
    claim_id: Identifier
    decision: ReviewDecision
    final_confidence: Literal["A", "B", "C"]
    checked_source_urls: list[HttpUrlString] = Field(default_factory=list)
    notes: NonEmptyString

    @model_validator(mode="after")
    def validate_decision(self) -> PeopleClaimReview:
        if self.decision is ReviewDecision.APPROVED:
            if self.final_confidence != "A":
                raise ValueError("approved people claims require final confidence A")
            if len(self.checked_source_urls) < 2:
                raise ValueError("approved review requires two checked sources")
        if (
            self.decision is not ReviewDecision.APPROVED
            and self.final_confidence == "A"
        ):
            raise ValueError("only approved claims may retain final confidence A")
        if len(self.checked_source_urls) != len(set(self.checked_source_urls)):
            raise ValueError("checked_source_urls must be unique")
        return self


class PeopleReviewBatch(StrictModel):
    id: Identifier
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    reviewer: ShortString
    reviewed_at: UTCDateTime
    claims: list[PeopleClaimReview] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_claims(self) -> PeopleReviewBatch:
        claim_ids = [claim.claim_id for claim in self.claims]
        if len(claim_ids) != len(set(claim_ids)):
            raise ValueError("people review contains duplicate claim IDs")
        return self


_PEOPLE_REVIEW_ADAPTER = TypeAdapter(PeopleReviewBatch)


@dataclass(frozen=True, slots=True)
class PeopleReviewReport:
    approved: int
    rejected: int
    needs_more_evidence: int
    promoted_claims: int
    promoted_people: int
    deterministic_blocks: int
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, JsonValue]:
        return asdict(self)


def load_people_review(path: Path) -> PeopleReviewBatch:
    """Load one strict independent people review file."""

    return _PEOPLE_REVIEW_ADAPTER.validate_json(path.read_text(encoding="utf-8"))


def _has_level_a_mix(claim: Claim) -> bool:
    primary_ids = {
        item.source_id
        for item in claim.evidence
        if item.is_primary and item.reliability is SourceReliability.PRIMARY
    }
    secondary_ids = {
        item.source_id
        for item in claim.evidence
        if item.reliability is SourceReliability.RELIABLE_SECONDARY
    }
    domains = {
        (urlsplit(item.url).hostname or "").casefold().removeprefix("www.")
        for item in claim.evidence
    }
    return bool(primary_ids and secondary_ids and len(domains) >= 2)


def _review_metadata(
    claim: Claim,
    review: PeopleClaimReview,
) -> dict[str, JsonValue]:
    asserted = claim.asserted_value
    result = dict(asserted) if isinstance(asserted, dict) else {}
    result.update(
        {
            "review_decision": review.decision.value,
            "review_final_confidence": review.final_confidence,
        }
    )
    return result


def _apply_claim_review(
    claim: Claim,
    review: PeopleClaimReview,
    batch: PeopleReviewBatch,
) -> tuple[Claim, str | None]:
    common = {
        **claim.model_dump(),
        "asserted_value": _review_metadata(claim, review),
        "reviewed_at": batch.reviewed_at,
        "reviewed_by": batch.reviewer,
    }
    if review.decision is ReviewDecision.REJECTED:
        return (
            Claim.model_validate(
                {
                    **common,
                    "confidence": ConfidenceLevel.C,
                    "status": ClaimStatus.REJECTED,
                }
            ),
            None,
        )
    if review.decision is ReviewDecision.NEEDS_MORE_EVIDENCE:
        return Claim.model_validate(common), None

    raw_confidence = (
        claim.asserted_value.get("raw_confidence")
        if isinstance(claim.asserted_value, dict)
        else None
    )
    if raw_confidence != ConfidenceLevel.A.value:
        return claim, "raw confidence is not A"
    evidence_urls = {normalize_url(item.url) for item in claim.evidence}
    checked_urls = {normalize_url(item) for item in review.checked_source_urls}
    if not evidence_urls.issubset(checked_urls):
        return claim, "review did not check every evidence URL"
    if not _has_level_a_mix(claim):
        return claim, "claim lacks deterministic level-A source mix"
    try:
        promoted = Claim.model_validate(
            {
                **common,
                "confidence": ConfidenceLevel.A,
                "status": ClaimStatus.VERIFIED,
            }
        )
    except ValueError as error:
        return claim, str(error)
    return promoted, None


def apply_people_review(
    bundle: RegistryBundle,
    review_batch: PeopleReviewBatch,
) -> tuple[RegistryBundle, PeopleReviewReport]:
    """Apply person-claim decisions and promote only complete people records."""

    claims_by_id = {claim.id: claim for claim in bundle.claims}
    reviews = {review.claim_id: review for review in review_batch.claims}
    person_names = {person.display_name: person.id for person in bundle.people}
    unknown_claims = set(reviews) - set(claims_by_id)
    if unknown_claims:
        raise ValueError(
            "people review references unknown claims: "
            + ", ".join(sorted(unknown_claims))
        )
    for review in review_batch.claims:
        claim = claims_by_id[review.claim_id]
        expected_person_id = person_names.get(review.person)
        if expected_person_id is None or claim.subject_id != expected_person_id:
            raise ValueError(f"review person mismatch for claim {review.claim_id}")

    reviewed_claims: list[Claim] = []
    warnings: list[str] = []
    promoted_claims = 0
    for claim in bundle.claims:
        review = reviews.get(claim.id)
        if review is None:
            reviewed_claims.append(claim)
            continue
        reviewed_claim, block_reason = _apply_claim_review(
            claim,
            review,
            review_batch,
        )
        reviewed_claims.append(reviewed_claim)
        if block_reason is not None:
            warnings.append(f"{claim.id}: {block_reason}")
        elif reviewed_claim.confidence is ConfidenceLevel.A:
            promoted_claims += 1

    reviewed_by_id = {claim.id: claim for claim in reviewed_claims}
    people: list[Person] = []
    for person in bundle.people:
        verified_types = {
            reviewed_by_id[claim_id].claim_type
            for claim_id in person.claim_ids
            if claim_id in reviewed_by_id
            and reviewed_by_id[claim_id].confidence is ConfidenceLevel.A
            and reviewed_by_id[claim_id].status is ClaimStatus.VERIFIED
        }
        publishable = person.by_connection is not PersonConnectionLevel.CANDIDATE and {
            ClaimType.IDENTITY,
            ClaimType.BY_CONNECTION,
        }.issubset(verified_types)
        people.append(
            Person.model_validate(
                {
                    **person.model_dump(),
                    "confidence": (
                        ConfidenceLevel.A if publishable else ConfidenceLevel.C
                    ),
                }
            )
        )

    reviewed_bundle = RegistryBundle.model_validate(
        {
            **bundle.model_dump(),
            "people": people,
            "claims": reviewed_claims,
        }
    )
    report = PeopleReviewReport(
        approved=sum(
            review.decision is ReviewDecision.APPROVED for review in review_batch.claims
        ),
        rejected=sum(
            review.decision is ReviewDecision.REJECTED for review in review_batch.claims
        ),
        needs_more_evidence=sum(
            review.decision is ReviewDecision.NEEDS_MORE_EVIDENCE
            for review in review_batch.claims
        ),
        promoted_claims=promoted_claims,
        promoted_people=sum(
            person.confidence is ConfidenceLevel.A for person in people
        ),
        deterministic_blocks=len(warnings),
        warnings=tuple(warnings),
    )
    return reviewed_bundle, report


def reviewed_people_file_to_bundle(
    candidate_path: Path,
    review_path: Path,
    existing: RegistryBundle,
) -> tuple[
    RegistryBundle,
    PeopleIngestReport,
    PeopleReviewBatch,
    PeopleReviewReport,
]:
    """Load, hash-bind, normalize, and review a people research batch."""

    review = load_people_review(review_path)
    if review.source_sha256 != candidate_file_sha256(candidate_path):
        raise ValueError("people review hash does not match candidate file")
    bundle, ingest_report = people_batch_to_bundle(
        load_people_batch(candidate_path),
        existing,
    )
    reviewed_bundle, review_report = apply_people_review(bundle, review)
    return reviewed_bundle, ingest_report, review, review_report


__all__ = [
    "PeopleClaimReview",
    "PeopleReviewBatch",
    "PeopleReviewReport",
    "apply_people_review",
    "load_people_review",
    "reviewed_people_file_to_bundle",
]
