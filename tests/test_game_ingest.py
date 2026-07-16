"""Tests for conservative game and company-role evidence ingestion."""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from by_gamedev_registry.cli import main
from by_gamedev_registry.database import RegistryDatabase
from by_gamedev_registry.game_ingest import (
    RawGameBatch,
    RawGameCandidate,
    RawGameClaim,
    RawGameCompanyRelation,
    RawGameEvidence,
    game_batch_to_bundle,
)
from by_gamedev_registry.models import (
    Company,
    CompanyConnectionType,
    CompanyStatus,
    CompanyType,
    ConfidenceLevel,
    RegistryBundle,
)
from by_gamedev_registry.normalization import stable_id
from by_gamedev_registry.review import candidate_file_sha256

NOW = datetime(2026, 7, 15, 12, 0, tzinfo=UTC)


def _company() -> Company:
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


def _evidence() -> list[RawGameEvidence]:
    return [
        RawGameEvidence(
            exact_url="https://store.example/game",
            title="Official game store",
            source_type="official_store",
            reliability="primary",
            accessed_at=date(2026, 7, 15),
            excerpt="Example Studio develops and publishes Example Game.",
        ),
        RawGameEvidence(
            exact_url="https://industry.example/game",
            title="Independent game profile",
            source_type="industry_media",
            reliability="reliable_secondary",
            accessed_at=date(2026, 7, 15),
            excerpt="Example Game is a released title by Example Studio.",
        ),
    ]


def _batch() -> RawGameBatch:
    return RawGameBatch(
        batch_id="games-example",
        accessed_at=date(2026, 7, 15),
        games=[
            RawGameCandidate(
                title="Example Game",
                platforms=["PC"],
                release_status="released",
                official_url="https://store.example/game",
                company_relations=[
                    RawGameCompanyRelation(
                        company="Example Studio",
                        role="developer",
                    )
                ],
                claims=[
                    RawGameClaim(
                        claim_id="game-example-identity",
                        predicate="game_identity",
                        company=None,
                        statement="Example Game is a released PC title.",
                        confidence="A",
                        evidence=_evidence(),
                    ),
                    RawGameClaim(
                        claim_id="game-example-developer",
                        predicate="company_game_role",
                        company="Example Studio",
                        statement="Example Studio is the game's developer.",
                        confidence="A",
                        evidence=_evidence(),
                    ),
                ],
            )
        ],
    )


def test_games_and_roles_are_staged_as_c() -> None:
    company = _company()
    bundle, report = game_batch_to_bundle(
        _batch(),
        RegistryBundle(companies=[company]),
    )

    assert bundle.games[0].confidence is ConfidenceLevel.C
    assert bundle.relations[0].confidence is ConfidenceLevel.C
    assert report.game_claims == 1
    assert report.relation_claims == 1
    assert report.reviewable_level_a_claims == 2
    assert report.warnings == ()


def test_known_game_database_is_reliable_secondary() -> None:
    batch = _batch()
    evidence = batch.games[0].claims[0].evidence
    evidence[1] = evidence[1].model_copy(update={"source_type": "game_database"})
    bundle, report = game_batch_to_bundle(
        batch,
        RegistryBundle(companies=[_company()]),
    )

    assert report.reviewable_level_a_claims == 2
    assert bundle.claims[0].evidence[1].reliability.value == "reliable_secondary"


def test_game_bundle_imports_against_existing_company(tmp_path: Path) -> None:
    company = _company()
    bundle, _ = game_batch_to_bundle(
        _batch(),
        RegistryBundle(companies=[company]),
    )

    with RegistryDatabase(tmp_path / "registry.sqlite") as database:
        database.import_bundle(RegistryBundle(companies=[company]))
        database.import_bundle(bundle)

        assert database.integrity_check()
        assert database.counts()["games"] == 1
        assert database.counts()["relations"] == 1


def test_game_cli_ingest_and_hash_bound_review(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    database_path = tmp_path / "registry.sqlite"
    candidate_path = tmp_path / "games.json"
    review_path = tmp_path / "review.json"
    candidate_path.write_text(_batch().model_dump_json(indent=2), encoding="utf-8")
    review_path.write_text(
        json.dumps(
            {
                "id": "game-review-example",
                "source_sha256": candidate_file_sha256(candidate_path),
                "reviewer": "independent-reviewer",
                "reviewed_at": NOW.isoformat(),
                "claims": [
                    {
                        "claim_id": claim.claim_id,
                        "decision": "approved",
                        "checked_source_urls": [
                            "https://store.example/game",
                            "https://industry.example/game",
                        ],
                        "notes": "Both exact sources support the atomic claim.",
                    }
                    for claim in _batch().games[0].claims
                ],
            }
        ),
        encoding="utf-8",
    )
    with RegistryDatabase(database_path) as database:
        database.import_bundle(RegistryBundle(companies=[_company()]))

    assert (
        main(
            [
                "ingest-games",
                str(candidate_path),
                "--database",
                str(database_path),
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert (
        main(
            [
                "review-games",
                str(candidate_path),
                str(review_path),
                "--database",
                str(database_path),
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)

    assert payload["promoted_claims"] == 2
    assert payload["total_level_a_games"] == 1
    assert payload["total_level_a_company_game_relations"] == 1
