"""Hash-bound review for relations derived from people research."""

from __future__ import annotations

from pathlib import Path

from .models import EntityType, RegistryBundle
from .people_ingest import (
    PeopleIngestReport,
    load_people_batch,
    people_batch_to_bundle,
)
from .review import (
    ReviewBatch,
    apply_review,
    candidate_file_sha256,
    load_review_batch,
)


def reviewed_people_relations_file_to_bundle(
    candidate_path: Path,
    review_path: Path,
    existing: RegistryBundle,
) -> tuple[RegistryBundle, PeopleIngestReport, ReviewBatch]:
    """Load, hash-bind, ingest, and review only derived relation claims."""

    review = load_review_batch(review_path)
    if review.source_sha256 != candidate_file_sha256(candidate_path):
        raise ValueError("relation review hash does not match people candidate file")
    bundle, report = people_batch_to_bundle(
        load_people_batch(candidate_path),
        existing,
    )
    claims_by_id = {claim.id: claim for claim in bundle.claims}
    for decision in review.claims:
        claim = claims_by_id.get(decision.claim_id)
        if claim is None:
            raise ValueError(
                f"relation review references unknown claim {decision.claim_id}"
            )
        if claim.subject_type is not EntityType.RELATION:
            raise ValueError(
                f"relation review references person claim {decision.claim_id}"
            )
    return apply_review(bundle, review), report, review


__all__ = ["reviewed_people_relations_file_to_bundle"]
