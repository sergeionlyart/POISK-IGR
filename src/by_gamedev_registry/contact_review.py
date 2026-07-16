"""Hash-bound independent review for public contact batches."""

from __future__ import annotations

from pathlib import Path

from .contact_ingest import (
    ContactIngestReport,
    contact_batch_to_bundle,
    load_contact_batch,
)
from .models import RegistryBundle
from .review import (
    ReviewBatch,
    apply_review,
    candidate_file_sha256,
    load_review_batch,
)


def reviewed_contact_file_to_bundle(
    candidate_path: Path,
    review_path: Path,
    existing: RegistryBundle,
) -> tuple[RegistryBundle, ContactIngestReport, ReviewBatch]:
    """Load, hash-bind, ingest, and review one public-contact batch."""

    review = load_review_batch(review_path)
    if review.source_sha256 != candidate_file_sha256(candidate_path):
        raise ValueError("review source_sha256 does not match contact candidate file")
    bundle, report = contact_batch_to_bundle(
        load_contact_batch(candidate_path),
        existing,
    )
    return apply_review(bundle, review), report, review


__all__ = ["reviewed_contact_file_to_bundle"]
