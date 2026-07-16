"""Tests for deterministic acceptance and privacy QA."""

from datetime import UTC, datetime, timedelta

from by_gamedev_registry.models import (
    Claim,
    ClaimStatus,
    ClaimType,
    Company,
    CompanyConnectionType,
    CompanyStatus,
    CompanyType,
    ConfidenceLevel,
    EntityType,
    Evidence,
    RegistryBundle,
    Source,
    SourceReliability,
    SourceType,
)
from by_gamedev_registry.qa import ManualReview, audit_bundle

NOW = datetime(2026, 7, 15, 12, 0, tzinfo=UTC)


def _source(
    source_id: str,
    domain: str,
    reliability: SourceReliability,
) -> Source:
    return Source(
        id=source_id,
        url=f"https://{domain}/{source_id}",
        title=f"Source {source_id}",
        source_type=SourceType.OFFICIAL_WEBSITE,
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
        excerpt="A short public professional statement.",
        is_primary=primary,
    )


def _company(company_id: str, name: str, **changes: object) -> Company:
    payload: dict[str, object] = {
        "id": company_id,
        "name": name,
        "company_type": CompanyType.GAME_DEVELOPER,
        "status": CompanyStatus.ACTIVE,
        "by_connection": CompanyConnectionType.BY_BASED,
        "confidence": ConfidenceLevel.C,
        "created_at": NOW,
        "updated_at": NOW,
    }
    payload.update(changes)
    return Company.model_validate(payload)


def _verified_claim(
    claim_id: str,
    company_id: str,
    claim_type: ClaimType,
    primary: Source,
    secondary: Source,
) -> Claim:
    predicates = {
        ClaimType.BY_CONNECTION: "belarus_connection",
        ClaimType.INDUSTRY_RELEVANCE: "game_development_relevance",
        ClaimType.STATUS: "current_status",
    }
    return Claim(
        id=claim_id,
        subject_type=EntityType.COMPANY,
        subject_id=company_id,
        claim_type=claim_type,
        predicate=predicates[claim_type],
        asserted_value="verified",
        statement="Two public sources directly support this atomic claim.",
        confidence=ConfidenceLevel.A,
        status=ClaimStatus.VERIFIED,
        evidence=[_evidence(primary, primary=True), _evidence(secondary)],
        created_at=NOW,
        reviewed_at=NOW + timedelta(hours=1),
        reviewed_by="initial-reviewer",
    )


def _published_company(
    company_id: str,
    name: str,
    aliases: list[str],
    primary: Source,
    secondary: Source,
) -> tuple[Company, list[Claim]]:
    claims = [
        _verified_claim(
            f"{company_id}-{claim_type.value}",
            company_id,
            claim_type,
            primary,
            secondary,
        )
        for claim_type in (
            ClaimType.BY_CONNECTION,
            ClaimType.INDUSTRY_RELEVANCE,
            ClaimType.STATUS,
        )
    ]
    company = _company(
        company_id,
        name,
        aliases=aliases,
        confidence=ConfidenceLevel.A,
        claim_ids=[claim.id for claim in claims],
    )
    return company, claims


def test_empty_bundle_fails_required_acceptance_counts() -> None:
    report = audit_bundle(RegistryBundle())
    metrics = {metric.name: metric for metric in report.metrics}

    assert not report.passed
    assert not metrics["level_a_companies"].passed
    assert not metrics["manual_level_a_sample_precision"].passed
    assert metrics["privacy_policy_compliance"].passed


def test_privacy_scan_rejects_sensitive_keys_and_personal_email() -> None:
    source = _source(
        "source-personal",
        "public.example",
        SourceReliability.SUPPLEMENTARY,
    )
    claim = Claim(
        id="claim-personal",
        subject_type=EntityType.COMPANY,
        subject_id="company-personal",
        claim_type=ClaimType.OTHER,
        predicate="unreviewed_note",
        asserted_value={"personal_email": "person@gmail.com"},
        statement="Unreviewed contact person@gmail.com must not be published.",
        confidence=ConfidenceLevel.C,
        status=ClaimStatus.PENDING,
        evidence=[_evidence(source)],
        created_at=NOW,
    )
    company = _company(
        "company-personal",
        "Personal Data Example",
        claim_ids=[claim.id],
    )

    report = audit_bundle(
        RegistryBundle(companies=[company], claims=[claim], sources=[source])
    )
    codes = {issue.code for issue in report.issues}

    assert "sensitive_claim_key" in codes
    assert "personal_email_like_text" in codes
    assert not next(
        metric
        for metric in report.metrics
        if metric.name == "privacy_policy_compliance"
    ).passed


def test_privacy_scan_distinguishes_iso_dates_from_phone_numbers() -> None:
    source = _source(
        "source-public",
        "public.example",
        SourceReliability.SUPPLEMENTARY,
    )
    company = _company(
        "company-public",
        "Public Metrics Studio",
        claim_ids=["claim-public"],
    )
    claim = Claim(
        id="claim-public",
        subject_type=EntityType.COMPANY,
        subject_id=company.id,
        claim_type=ClaimType.STATUS,
        predicate="current_status",
        statement="The status was checked on 2026-07-15.",
        confidence=ConfidenceLevel.C,
        status=ClaimStatus.PENDING,
        evidence=[
            _evidence(source).model_copy(
                update={
                    "excerpt": ("Since 2024 the studio launched version 2025.5.6198.")
                }
            )
        ],
        created_at=NOW,
    )

    report = audit_bundle(
        RegistryBundle(companies=[company], claims=[claim], sources=[source])
    )

    assert all(issue.code != "phone_like_text" for issue in report.issues)


def test_privacy_scan_still_rejects_phone_like_text() -> None:
    source = _source(
        "source-phone",
        "public.example",
        SourceReliability.SUPPLEMENTARY,
    )
    company = _company(
        "company-phone",
        "Phone Data Example",
        claim_ids=["claim-phone"],
    )
    claim = Claim(
        id="claim-phone",
        subject_type=EntityType.COMPANY,
        subject_id=company.id,
        claim_type=ClaimType.OTHER,
        predicate="unreviewed_note",
        statement="A personal number +375 29 123-45-67 must not be stored.",
        confidence=ConfidenceLevel.C,
        status=ClaimStatus.PENDING,
        evidence=[_evidence(source)],
        created_at=NOW,
    )

    report = audit_bundle(
        RegistryBundle(companies=[company], claims=[claim], sources=[source])
    )

    assert any(issue.code == "phone_like_text" for issue in report.issues)


def test_privacy_scan_allows_labeled_business_registry_identifiers() -> None:
    source = _source(
        "source-registry",
        "registry.example",
        SourceReliability.SUPPLEMENTARY,
    )
    company = _company(
        "company-registry",
        "Registry Identifier Example",
        claim_ids=["claim-registry"],
    )
    claim = Claim(
        id="claim-registry",
        subject_type=EntityType.COMPANY,
        subject_id=company.id,
        claim_type=ClaimType.OTHER,
        predicate="legal_identity",
        statement="The company identifiers are UNP 192817913 and KRS: 0000911142.",
        confidence=ConfidenceLevel.C,
        status=ClaimStatus.PENDING,
        evidence=[_evidence(source)],
        created_at=NOW,
    )

    report = audit_bundle(
        RegistryBundle(companies=[company], claims=[claim], sources=[source])
    )

    assert all(issue.code != "phone_like_text" for issue in report.issues)


def test_duplicate_aliases_are_measured_without_auto_merge() -> None:
    primary = _source(
        "source-primary",
        "studio.example",
        SourceReliability.PRIMARY,
    )
    secondary = _source(
        "source-secondary",
        "industry.example",
        SourceReliability.RELIABLE_SECONDARY,
    )
    first, first_claims = _published_company(
        "company-first",
        "First Studio",
        ["Shared Studio"],
        primary,
        secondary,
    )
    second, second_claims = _published_company(
        "company-second",
        "Second Studio",
        ["shared studio"],
        primary,
        secondary,
    )

    report = audit_bundle(
        RegistryBundle(
            companies=[first, second],
            claims=[*first_claims, *second_claims],
            sources=[primary, secondary],
        )
    )
    metric = next(
        item for item in report.metrics if item.name == "possible_duplicate_rate"
    )

    assert metric.numerator == 2
    assert not metric.passed
    assert any(issue.code == "possible_duplicate" for issue in report.issues)


def test_independent_manual_sample_drives_precision_metric() -> None:
    primary = _source(
        "source-primary",
        "studio.example",
        SourceReliability.PRIMARY,
    )
    secondary = _source(
        "source-secondary",
        "industry.example",
        SourceReliability.RELIABLE_SECONDARY,
    )
    claim = Claim(
        id="claim-reviewed",
        subject_type=EntityType.COMPANY,
        subject_id="company-reviewed",
        claim_type=ClaimType.BY_CONNECTION,
        predicate="belarus_connection",
        asserted_value="BY-based",
        statement="The studio has a directly documented Belarus connection.",
        confidence=ConfidenceLevel.A,
        status=ClaimStatus.VERIFIED,
        evidence=[
            _evidence(primary, primary=True),
            _evidence(secondary),
        ],
        created_at=NOW,
        reviewed_at=NOW + timedelta(hours=1),
        reviewed_by="initial-reviewer",
    )
    extra_claims = [
        _verified_claim(
            f"claim-reviewed-{claim_type.value}",
            "company-reviewed",
            claim_type,
            primary,
            secondary,
        )
        for claim_type in (ClaimType.INDUSTRY_RELEVANCE, ClaimType.STATUS)
    ]
    company = _company(
        "company-reviewed",
        "Reviewed Studio",
        confidence=ConfidenceLevel.A,
        claim_ids=[claim.id, *(item.id for item in extra_claims)],
    )
    review = ManualReview(
        id="review-one",
        claim_id=claim.id,
        reviewer="independent-reviewer",
        reviewed_at=NOW + timedelta(hours=2),
        correct=True,
    )

    report = audit_bundle(
        RegistryBundle(
            companies=[company],
            claims=[claim, *extra_claims],
            sources=[primary, secondary],
        ),
        (review,),
    )
    metric = next(
        item
        for item in report.metrics
        if item.name == "manual_level_a_sample_precision"
    )

    assert metric.numerator == 1
    assert metric.denominator == 1
    assert metric.passed
