"""SQLite storage tests."""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from by_gamedev_registry.database import RegistryDatabase
from by_gamedev_registry.models import (
    Claim,
    ClaimStatus,
    ClaimType,
    Company,
    CompanyConnectionType,
    CompanyStatus,
    CompanyType,
    ConfidenceLevel,
    Contact,
    ContactType,
    EntityType,
    Evidence,
    Game,
    GameReleaseStatus,
    LegalEntity,
    LegalEntityStatus,
    MergeDecision,
    MergeLog,
    Person,
    PersonConnectionLevel,
    RegistryBundle,
    Relation,
    RelationType,
    SearchLog,
    SearchStatus,
    Source,
    SourceReliability,
    SourceType,
)

NOW = datetime(2026, 7, 15, 10, 0, tzinfo=UTC)


def _source(
    source_id: str,
    reliability: SourceReliability,
    domain: str,
) -> Source:
    return Source(
        id=source_id,
        url=f"https://{domain}/{source_id}",
        archived_url=f"https://web.archive.org/{source_id}",
        title=f"Source {source_id}",
        source_type=(
            SourceType.OFFICIAL_WEBSITE
            if reliability is SourceReliability.PRIMARY
            else SourceType.INDUSTRY_MEDIA
        ),
        reliability=reliability,
        accessed_at=NOW,
    )


def _evidence(source: Source, *, primary: bool = False) -> Evidence:
    return Evidence(
        source_id=source.id,
        url=source.url,
        title=source.title,
        source_type=source.source_type,
        reliability=source.reliability,
        accessed_at=NOW,
        excerpt=f"Evidence from {source.title}.",
        is_primary=primary,
    )


def _bundle() -> RegistryBundle:
    primary = _source(
        "source-primary",
        SourceReliability.PRIMARY,
        "studio.example",
    )
    secondary = _source(
        "source-secondary",
        SourceReliability.RELIABLE_SECONDARY,
        "news.example",
    )
    company = Company(
        id="company-1",
        name="Example Games",
        aliases=["Example Studio"],
        company_type=CompanyType.GAME_DEVELOPER,
        status=CompanyStatus.ACTIVE,
        website="https://studio.example",
        by_connection=CompanyConnectionType.BY_BASED,
        confidence=ConfidenceLevel.A,
        claim_ids=["claim-company"],
        created_at=NOW,
        updated_at=NOW,
    )
    legal_entity = LegalEntity(
        id="legal-1",
        company_id=company.id,
        legal_name="Example Games LLC",
        country_code="BY",
        registration_number="190000000",
        status=LegalEntityStatus.ACTIVE,
        confidence=ConfidenceLevel.B,
    )
    game = Game(
        id="game-1",
        title="Example Quest",
        platforms=["PC"],
        release_status=GameReleaseStatus.RELEASED,
        confidence=ConfidenceLevel.B,
    )
    person = Person(
        id="person-1",
        display_name="Public Developer",
        specializations=["game design"],
        public_role="Founder",
        by_connection=PersonConnectionLevel.CONFIRMED,
        confidence=ConfidenceLevel.B,
    )
    relation = Relation(
        id="relation-1",
        relation_type=RelationType.COMPANY_GAME,
        company_id=company.id,
        game_id=game.id,
        role="developer",
        confidence=ConfidenceLevel.B,
    )
    contact = Contact(
        id="contact-1",
        company_id=company.id,
        channel_type=ContactType.CONTACT_FORM,
        value="https://studio.example/contact",
        business_purpose="Business enquiries",
        verified_at=NOW,
        source_id=primary.id,
        source_url=primary.url,
        confidence=ConfidenceLevel.B,
    )
    claim = Claim(
        id="claim-company",
        subject_type=EntityType.COMPANY,
        subject_id=company.id,
        claim_type=ClaimType.BY_CONNECTION,
        predicate="by_connection",
        asserted_value="BY-based",
        statement="The company operates in Belarus.",
        confidence=ConfidenceLevel.A,
        status=ClaimStatus.VERIFIED,
        evidence=[
            _evidence(primary, primary=True),
            _evidence(secondary),
        ],
        created_at=NOW,
        reviewed_at=NOW,
        reviewed_by="qa-reviewer",
    )
    merge = MergeLog(
        id="merge-1",
        entity_type=EntityType.COMPANY,
        duplicate_id="company-alias",
        canonical_id=company.id,
        decision=MergeDecision.APPROVED,
        reason="Official registration number and website match.",
        decided_at=NOW,
        decided_by="human-reviewer",
        manual_review=True,
    )
    search = SearchLog(
        id="search-1",
        query="Belarus game studio Example Games",
        language="en",
        source_family="official websites",
        status=SearchStatus.COMPLETED,
        started_at=NOW,
        finished_at=NOW,
        result_urls=[primary.url, secondary.url],
        agent_name="discovery-agent",
    )
    return RegistryBundle(
        companies=[company],
        legal_entities=[legal_entity],
        games=[game],
        people=[person],
        relations=[relation],
        contacts=[contact],
        claims=[claim],
        sources=[primary, secondary],
        merge_log=[merge],
        search_log=[search],
    )


def test_import_is_idempotent_and_round_trips_all_datasets(
    tmp_path: Path,
) -> None:
    bundle = _bundle()
    with RegistryDatabase(tmp_path / "registry.sqlite") as database:
        first = database.import_bundle(bundle)
        second = database.import_bundle(bundle)

        assert first == second
        assert database.counts() == {
            dataset: len(getattr(bundle, dataset))
            for dataset in type(bundle).model_fields
        }
        assert database.load_bundle().model_dump() == bundle.model_dump()
        assert database.integrity_check()
        assert (
            database.connection.execute(
                "SELECT COUNT(*) FROM claim_evidence"
            ).fetchone()[0]
            == 2
        )

        claim_payload = database.connection.execute(
            "SELECT payload FROM claims WHERE id = ?",
            ("claim-company",),
        ).fetchone()[0]
        assert "evidence" not in json.loads(claim_payload)


def test_existing_id_is_updated_without_creating_a_duplicate() -> None:
    bundle = _bundle()
    with RegistryDatabase() as database:
        database.import_bundle(bundle)
        updated = bundle.companies[0].model_copy(
            update={"name": "Renamed Example Games"}
        )
        database.import_bundle(RegistryBundle(companies=[updated]))

        companies = database.load_bundle().companies
        assert len(companies) == 1
        assert companies[0].name == "Renamed Example Games"


def test_foreign_key_failure_rolls_back_the_whole_import() -> None:
    bundle = _bundle()
    with RegistryDatabase() as database:
        database.import_bundle(bundle)
        counts_before = database.counts()
        new_source = _source(
            "source-new",
            SourceReliability.PRIMARY,
            "new.example",
        )
        invalid_contact = Contact(
            id="contact-invalid",
            company_id="company-missing",
            channel_type=ContactType.CONTACT_FORM,
            value="https://new.example/contact",
            business_purpose="Business enquiries",
            verified_at=NOW,
            source_id=new_source.id,
            source_url=new_source.url,
            confidence=ConfidenceLevel.B,
        )

        with pytest.raises(sqlite3.IntegrityError):
            database.import_bundle(
                RegistryBundle(
                    contacts=[invalid_contact],
                    sources=[new_source],
                )
            )

        assert database.counts() == counts_before
        assert (
            database.connection.execute(
                "SELECT COUNT(*) FROM sources WHERE id = ?",
                (new_source.id,),
            ).fetchone()[0]
            == 0
        )


def test_upserting_claim_replaces_normalized_evidence_idempotently() -> None:
    bundle = _bundle()
    with RegistryDatabase() as database:
        database.import_bundle(bundle)
        claim_data = bundle.claims[0].model_dump()
        claim_data["evidence"][1]["excerpt"] = "Updated supporting excerpt."
        updated_claim = Claim.model_validate(claim_data)

        database.import_bundle(RegistryBundle(claims=[updated_claim]))
        database.import_bundle(RegistryBundle(claims=[updated_claim]))

        rows = database.connection.execute(
            """
            SELECT excerpt FROM claim_evidence
            WHERE claim_id = ? ORDER BY position
            """,
            (updated_claim.id,),
        ).fetchall()
        assert len(rows) == 2
        assert rows[1][0] == "Updated supporting excerpt."
