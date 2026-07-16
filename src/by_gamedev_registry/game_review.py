"""Hash-bound independent review for game evidence batches."""

from __future__ import annotations

from pathlib import Path

from .game_ingest import GameIngestReport, game_batch_to_bundle, load_game_batch
from .models import RegistryBundle
from .review import (
    ReviewBatch,
    apply_review,
    candidate_file_sha256,
    load_review_batch,
)


def reviewed_game_file_to_bundle(
    candidate_path: Path,
    review_path: Path,
    existing: RegistryBundle | None = None,
) -> tuple[RegistryBundle, GameIngestReport, ReviewBatch]:
    """Load, hash-bind, ingest, and independently review one game batch."""

    review = load_review_batch(review_path)
    actual_hash = candidate_file_sha256(candidate_path)
    if review.source_sha256 != actual_hash:
        raise ValueError("review source_sha256 does not match game candidate file")
    batch = load_game_batch(candidate_path)
    bundle, ingest_report = game_batch_to_bundle(batch, existing)
    return apply_review(bundle, review), ingest_report, review


__all__ = ["reviewed_game_file_to_bundle"]
