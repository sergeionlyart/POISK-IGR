"""Conservative ingestion for heterogeneous human-reviewed research batches."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, JsonValue, TypeAdapter, ValidationError, field_validator

from .models import (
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
    RegistryBundle,
    Relation,
    RelationType,
    Source,
    SourceReliability,
    SourceType,
    StrictModel,
)
from .normalization import normalize_url, stable_id


class RawEvidence(StrictModel):
    """Evidence as captured by a bounded web-research pass."""

    exact_url: str
    title: str
    source_type: str
    reliability: (
        Literal[
            "primary",
            "reliable_secondary",
            "supplementary",
        ]
        | None
    ) = None
    publication_date: date | datetime | None = None
    accessed_at: date | datetime
    excerpt: str

    @field_validator("excerpt")
    @classmethod
    def validate_excerpt_length(cls, value: str) -> str:
        if len(value.split()) > 25:
            raise ValueError("evidence excerpt must not exceed 25 words")
        return value


class RawClaim(StrictModel):
    predicate: str
    statement: str
    confidence: Literal["A", "B", "C"]
    evidence: list[RawEvidence] = Field(min_length=1)


class RawGame(StrictModel):
    name: str
    role: str
    url: str | None = None


class RawContact(StrictModel):
    type: str
    value: str
    source_url: str


class RawCompany(StrictModel):
    canonical_name: str
    aliases: list[str] = Field(default_factory=list)
    connection_category: str
    company_type: str
    status: str
    official_url: str | None = None
    geography_current: list[str] = Field(default_factory=list)
    geography_historical: list[str] = Field(default_factory=list)
    claims: list[RawClaim] = Field(min_length=1)
    games: list[RawGame] = Field(default_factory=list)
    people: list[dict[str, JsonValue]] = Field(default_factory=list)
    contacts: list[RawContact] = Field(default_factory=list)


_RAW_BATCH_ADAPTER = TypeAdapter(list[RawCompany])


@dataclass(frozen=True, slots=True)
class CandidateIngestReport:
    """Counts and explicit losses from conservative candidate ingestion."""

    companies: int
    games: int
    relations: int
    contacts: int
    claims: int
    sources: int
    ignored_people: int
    downgraded_claims: int
    reviewable_level_a_claims: int
    source_mix_blocked_claims: int
    companies_missing_required_claims: int
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, JsonValue]:
        return asdict(self)


_SOURCE_RULES: dict[
    str,
    tuple[SourceType, SourceReliability, bool],
] = {
    "corporate_transaction_release": (
        SourceType.OFFICIAL_WEBSITE,
        SourceReliability.PRIMARY,
        True,
    ),
    "independent_industry_directory": (
        SourceType.INDUSTRY_DATABASE,
        SourceReliability.SUPPLEMENTARY,
        False,
    ),
    "independent_industry_media": (
        SourceType.INDUSTRY_MEDIA,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "independent_media": (
        SourceType.INDUSTRY_MEDIA,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "game_database": (
        SourceType.INDUSTRY_DATABASE,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "industry_awards": (
        SourceType.CONFERENCE,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "industry_case_study": (
        SourceType.OTHER_PUBLIC,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "industry_organization": (
        SourceType.CONFERENCE,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "independent_platform_case_study": (
        SourceType.OTHER_PUBLIC,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "official_company": (
        SourceType.OFFICIAL_WEBSITE,
        SourceReliability.PRIMARY,
        True,
    ),
    "official_company_social": (
        SourceType.PROFESSIONAL_PROFILE,
        SourceReliability.SUPPLEMENTARY,
        False,
    ),
    "official_game": (
        SourceType.OFFICIAL_WEBSITE,
        SourceReliability.PRIMARY,
        True,
    ),
    "official_legal": (
        SourceType.GOVERNMENT_REGISTRY,
        SourceReliability.PRIMARY,
        True,
    ),
    "official_platform_group": (
        SourceType.OTHER_PUBLIC,
        SourceReliability.SUPPLEMENTARY,
        False,
    ),
    "official_professional_profile": (
        SourceType.PROFESSIONAL_PROFILE,
        SourceReliability.SUPPLEMENTARY,
        False,
    ),
    "official_presskit": (
        SourceType.OFFICIAL_WEBSITE,
        SourceReliability.PRIMARY,
        True,
    ),
    "platform_credits": (
        SourceType.INDUSTRY_DATABASE,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "store_archive": (
        SourceType.INDUSTRY_DATABASE,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "trade_press": (
        SourceType.INDUSTRY_MEDIA,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
}

_CLAIM_TYPE_BY_PREDICATE = {
    "belarus_connection": ClaimType.BY_CONNECTION,
    "by_connection": ClaimType.BY_CONNECTION,
    "game_development_relevance": ClaimType.INDUSTRY_RELEVANCE,
    "identity_match": ClaimType.IDENTITY,
    "current_status": ClaimType.STATUS,
}

_PRIMARY_SOURCE_TYPES = frozenset(
    {
        SourceType.OFFICIAL_WEBSITE,
        SourceType.GOVERNMENT_REGISTRY,
        SourceType.OFFICIAL_STORE,
        SourceType.OFFICIAL_CREDITS,
        SourceType.FOUNDER_INTERVIEW,
    }
)
_SECONDARY_SOURCE_TYPES = frozenset(
    {
        SourceType.INDUSTRY_DATABASE,
        SourceType.INDUSTRY_MEDIA,
        SourceType.CONFERENCE,
    }
)
_REQUIRED_COMPANY_PREDICATES = frozenset(
    {
        "belarus_connection",
        "game_development_relevance",
        "current_status",
    }
)


def raw_datetime_to_utc(value: date | datetime) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
    return datetime.combine(value, time.min, tzinfo=UTC)


def _company_connection(category: str) -> CompanyConnectionType:
    normalized = category.casefold().replace("_", "-")
    if normalized in {"belarus-based-studio", "by-based"}:
        return CompanyConnectionType.BY_BASED
    if "origin" in normalized:
        return CompanyConnectionType.BY_ORIGIN
    if "founded-abroad" in normalized:
        return CompanyConnectionType.BY_FOUNDED_ABROAD
    return CompanyConnectionType.BY_CONNECTED


def _company_type(value: str) -> CompanyType:
    normalized = value.casefold().replace("-", "_")
    if normalized in {"indie", "indie_team"}:
        return CompanyType.INDIE_TEAM
    if "co_development" in normalized:
        return CompanyType.CO_DEVELOPMENT
    if "game_art" in normalized:
        return CompanyType.GAME_ART
    if "game_audio" in normalized:
        return CompanyType.GAME_AUDIO
    if "game_qa" in normalized:
        return CompanyType.GAME_QA
    if "game_technology" in normalized:
        return CompanyType.GAME_TECHNOLOGY
    if normalized in {"mobile_game_publisher", "publisher"}:
        return CompanyType.PUBLISHER
    if "game_developer" in normalized:
        return CompanyType.GAME_DEVELOPER
    return CompanyType.OTHER


def _company_status(value: str) -> CompanyStatus:
    normalized = value.casefold()
    if "acquired" in normalized or "part of" in normalized:
        return CompanyStatus.ACQUIRED
    if any(label in normalized for label in ("dissolved", "closed", "defunct")):
        return CompanyStatus.DISSOLVED
    if "inactive" in normalized:
        return CompanyStatus.INACTIVE
    if "active" in normalized:
        return CompanyStatus.ACTIVE
    return CompanyStatus.UNKNOWN


def classify_raw_source(
    raw_type: str,
    raw_reliability: str | None = None,
) -> tuple[SourceType, SourceReliability, bool]:
    configured = _SOURCE_RULES.get(raw_type)
    if configured is None:
        try:
            source_type = SourceType(raw_type)
        except ValueError:
            source_type = SourceType.OTHER_PUBLIC
        reliability = SourceReliability.SUPPLEMENTARY
        is_primary = False
    else:
        source_type, reliability, is_primary = configured
    if raw_reliability is not None:
        requested = SourceReliability(raw_reliability)
        allowed = (
            (configured is not None and requested is configured[1])
            or requested is SourceReliability.SUPPLEMENTARY
            or requested is SourceReliability.PRIMARY
            and source_type in _PRIMARY_SOURCE_TYPES
            or requested is SourceReliability.RELIABLE_SECONDARY
            and source_type in _SECONDARY_SOURCE_TYPES
        )
        reliability = requested if allowed else SourceReliability.SUPPLEMENTARY
        is_primary = reliability is SourceReliability.PRIMARY
    return source_type, reliability, is_primary


def load_candidate_batch(path: Path) -> list[RawCompany]:
    """Load and strictly validate a raw candidate batch."""

    return _RAW_BATCH_ADAPTER.validate_json(path.read_text(encoding="utf-8"))


def candidate_batch_to_bundle(
    candidates: list[RawCompany],
) -> tuple[RegistryBundle, CandidateIngestReport]:
    """Convert candidates to a non-publishable level-C registry bundle.

    Research confidence is retained in ``asserted_value`` for review. It never
    becomes registry confidence automatically because the raw batch has not had
    an identified independent review and usually lacks all publication claims.
    """

    companies: list[Company] = []
    games_by_id: dict[str, Game] = {}
    relations: list[Relation] = []
    contacts: list[Contact] = []
    claims: list[Claim] = []
    sources_by_url: dict[str, Source] = {}
    warnings: list[str] = []
    ignored_people = 0
    reviewable_level_a_claims = 0
    source_mix_blocked_claims = 0
    companies_missing_required_claims = 0

    def source_for_evidence(raw: RawEvidence) -> Source:
        url = normalize_url(raw.exact_url)
        existing = sources_by_url.get(url)
        if existing is not None:
            return existing
        source_type, reliability, _ = classify_raw_source(
            raw.source_type,
            raw.reliability,
        )
        source = Source(
            id=stable_id("source", url),
            url=url,
            title=raw.title,
            source_type=source_type,
            reliability=reliability,
            published_at=(
                raw_datetime_to_utc(raw.publication_date)
                if raw.publication_date is not None
                else None
            ),
            accessed_at=raw_datetime_to_utc(raw.accessed_at),
        )
        sources_by_url[url] = source
        return source

    def contact_source(
        raw: RawContact,
        company_name: str,
        accessed: datetime,
    ) -> Source:
        url = normalize_url(raw.source_url)
        existing = sources_by_url.get(url)
        if existing is not None:
            return existing
        hostname = (urlsplit(url).hostname or "").casefold()
        is_linkedin = hostname == "linkedin.com" or hostname.endswith(".linkedin.com")
        source = Source(
            id=stable_id("source", url),
            url=url,
            title=f"{company_name} public contact",
            source_type=(
                SourceType.PROFESSIONAL_PROFILE
                if is_linkedin
                else SourceType.OFFICIAL_WEBSITE
            ),
            reliability=(
                SourceReliability.SUPPLEMENTARY
                if is_linkedin
                else SourceReliability.PRIMARY
            ),
            accessed_at=accessed,
        )
        sources_by_url[url] = source
        return source

    for raw_company in candidates:
        company_id = stable_id("company", raw_company.canonical_name)
        claim_ids: list[str] = []
        accessed_at = max(
            raw_datetime_to_utc(evidence.accessed_at)
            for raw_claim in raw_company.claims
            for evidence in raw_claim.evidence
        )
        if not _REQUIRED_COMPANY_PREDICATES.issubset(
            {claim.predicate for claim in raw_company.claims}
        ):
            companies_missing_required_claims += 1

        for raw_claim in raw_company.claims:
            evidence_items: list[Evidence] = []
            for raw_evidence in raw_claim.evidence:
                source = source_for_evidence(raw_evidence)
                _, _, is_primary = classify_raw_source(
                    raw_evidence.source_type,
                    raw_evidence.reliability,
                )
                evidence_items.append(
                    Evidence(
                        source_id=source.id,
                        url=source.url,
                        title=source.title,
                        source_type=source.source_type,
                        reliability=source.reliability,
                        published_at=source.published_at,
                        accessed_at=raw_datetime_to_utc(raw_evidence.accessed_at),
                        excerpt=raw_evidence.excerpt,
                        is_primary=is_primary
                        and source.reliability is SourceReliability.PRIMARY,
                    )
                )
            claim_id = stable_id(
                "claim",
                f"{company_id}|{raw_claim.predicate}|{raw_claim.statement}",
            )
            claims.append(
                Claim(
                    id=claim_id,
                    subject_type=EntityType.COMPANY,
                    subject_id=company_id,
                    claim_type=_CLAIM_TYPE_BY_PREDICATE.get(
                        raw_claim.predicate,
                        ClaimType.OTHER,
                    ),
                    predicate=raw_claim.predicate,
                    asserted_value={
                        "connection_category": raw_company.connection_category,
                        "raw_confidence": raw_claim.confidence,
                    },
                    statement=raw_claim.statement,
                    confidence=ConfidenceLevel.C,
                    status=ClaimStatus.PENDING,
                    evidence=evidence_items,
                    created_at=accessed_at,
                )
            )
            primary_ids = {
                item.source_id
                for item in evidence_items
                if item.is_primary and item.reliability is SourceReliability.PRIMARY
            }
            secondary_ids = {
                item.source_id
                for item in evidence_items
                if item.reliability is SourceReliability.RELIABLE_SECONDARY
            }
            evidence_domains = {
                (urlsplit(item.url).hostname or "").casefold().removeprefix("www.")
                for item in evidence_items
            }
            has_source_mix = bool(
                primary_ids
                and secondary_ids
                and primary_ids != secondary_ids
                and len(evidence_domains) >= 2
            )
            if raw_claim.confidence == ConfidenceLevel.A.value:
                if has_source_mix:
                    reviewable_level_a_claims += 1
                else:
                    source_mix_blocked_claims += 1
            claim_ids.append(claim_id)

        companies.append(
            Company(
                id=company_id,
                name=raw_company.canonical_name,
                aliases=raw_company.aliases,
                company_type=_company_type(raw_company.company_type),
                status=_company_status(raw_company.status),
                website=(
                    normalize_url(raw_company.official_url)
                    if raw_company.official_url
                    else None
                ),
                by_connection=_company_connection(raw_company.connection_category),
                confidence=ConfidenceLevel.C,
                claim_ids=claim_ids,
                created_at=accessed_at,
                updated_at=accessed_at,
            )
        )

        for raw_game in raw_company.games:
            game_id = stable_id("game", raw_game.name)
            games_by_id.setdefault(
                game_id,
                Game(
                    id=game_id,
                    title=raw_game.name,
                    release_status=GameReleaseStatus.UNKNOWN,
                    official_url=(
                        normalize_url(raw_game.url) if raw_game.url else None
                    ),
                    confidence=ConfidenceLevel.C,
                ),
            )
            relations.append(
                Relation(
                    id=stable_id(
                        "relation",
                        f"{company_id}|{game_id}|{raw_game.role}",
                    ),
                    relation_type=RelationType.COMPANY_GAME,
                    company_id=company_id,
                    game_id=game_id,
                    role=raw_game.role,
                    confidence=ConfidenceLevel.C,
                )
            )

        ignored_people += len(raw_company.people)
        for raw_contact in raw_company.contacts:
            source = contact_source(
                raw_contact,
                raw_company.canonical_name,
                accessed_at,
            )
            channel = {
                "corporate_email": ContactType.CORPORATE_EMAIL,
                "corporate_form": ContactType.CONTACT_FORM,
                "corporate_linkedin": ContactType.LINKEDIN,
                "contact_form": ContactType.CONTACT_FORM,
                "linkedin": ContactType.LINKEDIN,
            }.get(raw_contact.type)
            if channel is None:
                warnings.append(
                    f"{raw_company.canonical_name}: ignored contact type "
                    f"{raw_contact.type}"
                )
                continue
            contact_value = (
                source.url if channel is ContactType.CONTACT_FORM else raw_contact.value
            )
            try:
                contacts.append(
                    Contact(
                        id=stable_id(
                            "contact",
                            f"{company_id}|{channel.value}|{contact_value}",
                        ),
                        company_id=company_id,
                        channel_type=channel,
                        value=contact_value,
                        business_purpose=(
                            raw_contact.value
                            if channel is ContactType.CONTACT_FORM
                            else "Public business enquiries"
                        ),
                        verified_at=accessed_at,
                        source_id=source.id,
                        source_url=source.url,
                        confidence=ConfidenceLevel.C,
                    )
                )
            except ValidationError as error:
                warnings.append(
                    f"{raw_company.canonical_name}: unsafe or invalid contact "
                    f"ignored ({error.errors()[0]['msg']})"
                )

    bundle = RegistryBundle(
        companies=sorted(companies, key=lambda item: item.id),
        games=sorted(games_by_id.values(), key=lambda item: item.id),
        relations=sorted(relations, key=lambda item: item.id),
        contacts=sorted(contacts, key=lambda item: item.id),
        claims=sorted(claims, key=lambda item: item.id),
        sources=sorted(sources_by_url.values(), key=lambda item: item.id),
    )
    report = CandidateIngestReport(
        companies=len(bundle.companies),
        games=len(bundle.games),
        relations=len(bundle.relations),
        contacts=len(bundle.contacts),
        claims=len(bundle.claims),
        sources=len(bundle.sources),
        ignored_people=ignored_people,
        downgraded_claims=len(bundle.claims),
        reviewable_level_a_claims=reviewable_level_a_claims,
        source_mix_blocked_claims=source_mix_blocked_claims,
        companies_missing_required_claims=companies_missing_required_claims,
        warnings=tuple(warnings),
    )
    return bundle, report


def ingest_candidate_file(
    path: Path,
) -> tuple[RegistryBundle, CandidateIngestReport]:
    """Validate and conservatively ingest one JSON candidate file."""

    return candidate_batch_to_bundle(load_candidate_batch(path))


__all__ = [
    "CandidateIngestReport",
    "RawClaim",
    "RawCompany",
    "RawContact",
    "RawEvidence",
    "RawGame",
    "candidate_batch_to_bundle",
    "classify_raw_source",
    "ingest_candidate_file",
    "load_candidate_batch",
    "raw_datetime_to_utc",
]
