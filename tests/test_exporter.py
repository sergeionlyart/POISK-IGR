"""JSON/CSV export and publication-gate tests."""

import csv
import json
from datetime import UTC, datetime
from pathlib import Path

from by_gamedev_registry.bundle_merge import merge_registry_bundles
from by_gamedev_registry.exporter import export_bundle, filter_verified
from by_gamedev_registry.models import (
    DATASET_NAMES,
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
    RegistryBundle,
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
        excerpt=f"Supporting evidence from {source.title}.",
        is_primary=primary,
    )


def _company(
    company_id: str,
    confidence: ConfidenceLevel,
    claim_ids: list[str],
) -> Company:
    return Company(
        id=company_id,
        name=f"Company {company_id}",
        aliases=[f"Alias {company_id}"],
        company_type=CompanyType.GAME_DEVELOPER,
        status=CompanyStatus.ACTIVE,
        by_connection=CompanyConnectionType.BY_BASED,
        confidence=confidence,
        claim_ids=claim_ids,
        created_at=NOW,
        updated_at=NOW,
    )


def _claim(
    claim_id: str,
    subject_type: EntityType,
    subject_id: str,
    primary: Source,
    secondary: Source,
    *,
    claim_type: ClaimType = ClaimType.BY_CONNECTION,
    predicate: str = "by_connection",
) -> Claim:
    return Claim(
        id=claim_id,
        subject_type=subject_type,
        subject_id=subject_id,
        claim_type=claim_type,
        predicate=predicate,
        asserted_value="BY-based",
        statement="The public sources establish the claimed connection.",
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


def _mixed_bundle(*, same_domain: bool = False) -> RegistryBundle:
    primary = _source(
        "source-primary",
        SourceReliability.PRIMARY,
        "official.example",
    )
    secondary = _source(
        "source-secondary",
        SourceReliability.RELIABLE_SECONDARY,
        "official.example" if same_domain else "independent.example",
    )
    lead_source = _source(
        "source-lead",
        SourceReliability.SUPPLEMENTARY,
        "directory.example",
    )
    verified_company = _company(
        "company-verified",
        ConfidenceLevel.A,
        [
            "claim-verified-by",
            "claim-verified-industry",
            "claim-verified-status",
        ],
    )
    lead_company = _company(
        "company-lead",
        ConfidenceLevel.C,
        ["claim-lead"],
    )
    verified_claims = [
        _claim(
            "claim-verified-by",
            EntityType.COMPANY,
            verified_company.id,
            primary,
            secondary,
        ),
        _claim(
            "claim-verified-industry",
            EntityType.COMPANY,
            verified_company.id,
            primary,
            secondary,
            claim_type=ClaimType.INDUSTRY_RELEVANCE,
            predicate="game_development_relevance",
        ),
        _claim(
            "claim-verified-status",
            EntityType.COMPANY,
            verified_company.id,
            primary,
            secondary,
            claim_type=ClaimType.STATUS,
            predicate="current_status",
        ),
    ]
    lead_claim = Claim(
        id="claim-lead",
        subject_type=EntityType.COMPANY,
        subject_id=lead_company.id,
        claim_type=ClaimType.BY_CONNECTION,
        predicate="by_connection",
        asserted_value="BY-connected",
        statement="A directory contains an unverified lead.",
        confidence=ConfidenceLevel.C,
        status=ClaimStatus.PENDING,
        evidence=[_evidence(lead_source)],
        created_at=NOW,
    )
    search = SearchLog(
        id="search-1",
        query="Belarus game development companies",
        language="en",
        source_family="web search",
        status=SearchStatus.COMPLETED,
        started_at=NOW,
        finished_at=NOW,
        result_urls=[lead_source.url],
        agent_name="discovery-agent",
    )
    return RegistryBundle(
        companies=[verified_company, lead_company],
        claims=[*verified_claims, lead_claim],
        sources=[primary, secondary, lead_source],
        search_log=[search],
    )


def test_export_writes_json_and_csv_for_all_ten_datasets(tmp_path: Path) -> None:
    bundle = _mixed_bundle()
    manifest = export_bundle(bundle, tmp_path)

    assert set(manifest) == {"json", "csv"}
    assert set(manifest["json"]) == set(DATASET_NAMES)
    assert set(manifest["csv"]) == set(DATASET_NAMES)
    assert all(path.is_file() for files in manifest.values() for path in files.values())

    companies = json.loads((tmp_path / "companies.json").read_text("utf-8"))
    assert [company["id"] for company in companies] == [
        "company-verified",
        "company-lead",
    ]
    with (tmp_path / "companies.csv").open(encoding="utf-8", newline="") as csv_file:
        rows = list(csv.DictReader(csv_file))
    assert json.loads(rows[0]["aliases"]) == ["Alias company-verified"]

    with (tmp_path / "legal_entities.csv").open(
        encoding="utf-8", newline=""
    ) as csv_file:
        assert next(csv.reader(csv_file))[0] == "id"


def test_verified_export_excludes_leads_and_operational_logs(
    tmp_path: Path,
) -> None:
    manifest = export_bundle(_mixed_bundle(), tmp_path, verified_only=True)

    companies = json.loads(manifest["json"]["companies"].read_text("utf-8"))
    claims = json.loads(manifest["json"]["claims"].read_text("utf-8"))
    sources = json.loads(manifest["json"]["sources"].read_text("utf-8"))
    search_log = json.loads(manifest["json"]["search_log"].read_text("utf-8"))

    assert [record["id"] for record in companies] == ["company-verified"]
    assert companies[0]["claim_ids"] == [
        "claim-verified-by",
        "claim-verified-industry",
        "claim-verified-status",
    ]
    assert [record["id"] for record in claims] == [
        "claim-verified-by",
        "claim-verified-industry",
        "claim-verified-status",
    ]
    assert {record["id"] for record in sources} == {
        "source-primary",
        "source-secondary",
    }
    assert search_log == []


def test_verified_filter_requires_independent_source_domains() -> None:
    filtered = filter_verified(_mixed_bundle(same_domain=True))
    assert filtered.companies == []
    assert filtered.claims == []
    assert filtered.sources == []


def test_evidence_can_use_claim_context_reliability() -> None:
    bundle = _mixed_bundle()
    secondary = bundle.sources[1].model_copy(
        update={
            "source_type": SourceType.FOUNDER_INTERVIEW,
            "reliability": SourceReliability.PRIMARY,
        }
    )
    contextual = bundle.model_copy(
        update={"sources": [bundle.sources[0], secondary, bundle.sources[2]]}
    )

    filtered = filter_verified(contextual)

    assert len(filtered.companies) == 1


def test_verified_filter_requires_all_company_publication_claims() -> None:
    bundle = _mixed_bundle()
    incomplete = bundle.model_copy(
        update={
            "claims": [
                claim
                for claim in bundle.claims
                if claim.claim_type is not ClaimType.STATUS
            ]
        }
    )

    filtered = filter_verified(incomplete)

    assert filtered.companies == []
    assert filtered.claims == []
    assert filtered.sources == []


def test_do_not_contact_is_never_in_verified_publication_view() -> None:
    bundle = _mixed_bundle()
    primary, secondary = bundle.sources[:2]
    contact = Contact(
        id="contact-1",
        company_id="company-verified",
        channel_type=ContactType.CONTACT_FORM,
        value="https://official.example/contact",
        business_purpose="Business enquiries",
        verified_at=NOW,
        source_id=primary.id,
        source_url=primary.url,
        do_not_contact=True,
        confidence=ConfidenceLevel.A,
        claim_ids=["claim-contact"],
    )
    contact_claim = _claim(
        "claim-contact",
        EntityType.CONTACT,
        contact.id,
        primary,
        secondary,
    ).model_copy(
        update={
            "claim_type": ClaimType.CONTACT_PUBLICATION,
            "predicate": "public_business_contact",
            "asserted_value": contact.value,
        }
    )
    enriched = RegistryBundle(
        companies=bundle.companies,
        contacts=[contact],
        claims=[*bundle.claims, contact_claim],
        sources=bundle.sources,
    )

    filtered = filter_verified(enriched)
    assert filtered.contacts == []
    assert all(claim.id != "claim-contact" for claim in filtered.claims)

    replay = RegistryBundle(
        contacts=[
            contact.model_copy(
                update={
                    "do_not_contact": False,
                    "confidence": ConfidenceLevel.C,
                }
            )
        ]
    )
    merged = merge_registry_bundles(enriched, replay)
    assert merged.contacts[0].do_not_contact is True
