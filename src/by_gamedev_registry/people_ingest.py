"""Conservative ingestion for public professional people research batches."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, JsonValue, TypeAdapter, field_validator

from .candidate_ingest import classify_raw_source, raw_datetime_to_utc
from .models import (
    Claim,
    ClaimStatus,
    ClaimType,
    ConfidenceLevel,
    EntityType,
    Evidence,
    Game,
    GameReleaseStatus,
    Person,
    PersonConnectionLevel,
    ProfessionalProfile,
    ProfileType,
    RegistryBundle,
    Relation,
    RelationType,
    Source,
    SourceReliability,
    SourceType,
    StrictModel,
)
from .normalization import normalize_url, stable_id


class RawPersonEvidence(StrictModel):
    exact_url: str
    title: str
    source_type: str
    reliability_candidate: Literal[
        "primary",
        "primary_interview",
        "reliable_secondary",
        "supplementary",
    ]
    publication_date: date | datetime | None = None
    accessed_at: date | datetime
    excerpt: str

    @field_validator("excerpt")
    @classmethod
    def validate_excerpt_length(cls, value: str) -> str:
        if len(value.split()) > 25:
            raise ValueError("evidence excerpt must not exceed 25 words")
        return value


class RawPersonClaim(StrictModel):
    claim_id: str
    predicate: Literal["professional_role", "belarus_connection"]
    statement: str
    confidence: Literal["A", "B", "C"]
    evidence: list[RawPersonEvidence] = Field(min_length=1)


class RawCompanyRelation(StrictModel):
    company: str
    role: str
    period: str
    claim_ids: list[str] = Field(min_length=1)


class RawGameRelation(StrictModel):
    game: str
    role: str
    claim_ids: list[str] = Field(min_length=1)


class RawProfessionalProfile(StrictModel):
    url: str
    type: str
    note: str


class RawPersonCandidate(StrictModel):
    canonical_name: str
    name_variants: list[str] = Field(default_factory=list)
    public_role: str
    overall_confidence: Literal["A", "B", "C"]
    connection_level: Literal["confirmed", "strong_connection", "candidate"]
    company_relations: list[RawCompanyRelation] = Field(default_factory=list)
    game_relations: list[RawGameRelation] = Field(default_factory=list)
    claims: list[RawPersonClaim] = Field(min_length=1)
    public_professional_profiles: list[RawProfessionalProfile] = Field(
        default_factory=list
    )
    verification_gaps: list[str] = Field(default_factory=list)


class RawPeopleBatch(StrictModel):
    batch_id: str
    accessed_at: date | datetime
    scope: str
    methodology: dict[str, JsonValue]
    candidates: list[RawPersonCandidate] = Field(min_length=1)


_PEOPLE_BATCH_ADAPTER = TypeAdapter(RawPeopleBatch)


@dataclass(frozen=True, slots=True)
class PeopleIngestReport:
    people: int
    person_claims: int
    derived_relation_claims: int
    company_relations: int
    game_relations: int
    new_games: int
    sources: int
    reviewable_level_a_claims: int
    source_mix_blocked_claims: int
    people_missing_required_claims: int
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, JsonValue]:
        return asdict(self)


_PEOPLE_SOURCE_RULES: dict[
    str,
    tuple[SourceType, SourceReliability, bool],
] = {
    "founder_interview_in_independent_media": (
        SourceType.FOUNDER_INTERVIEW,
        SourceReliability.PRIMARY,
        True,
    ),
    "independent_business_biography": (
        SourceType.INDUSTRY_MEDIA,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "independent_company_directory": (
        SourceType.INDUSTRY_DATABASE,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "independent_industry_media": (
        SourceType.INDUSTRY_MEDIA,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "independent_industry_media_interview": (
        SourceType.INDUSTRY_MEDIA,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "independent_media": (
        SourceType.INDUSTRY_MEDIA,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "independent_media_biography": (
        SourceType.INDUSTRY_MEDIA,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "independent_media_interview": (
        SourceType.INDUSTRY_MEDIA,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "independent_media_profile": (
        SourceType.INDUSTRY_MEDIA,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "independent_startup_media": (
        SourceType.INDUSTRY_MEDIA,
        SourceReliability.RELIABLE_SECONDARY,
        False,
    ),
    "official_company": (
        SourceType.OFFICIAL_WEBSITE,
        SourceReliability.PRIMARY,
        True,
    ),
    "official_company_history": (
        SourceType.OFFICIAL_WEBSITE,
        SourceReliability.PRIMARY,
        True,
    ),
    "official_company_interview": (
        SourceType.FOUNDER_INTERVIEW,
        SourceReliability.PRIMARY,
        True,
    ),
    "official_company_press_release": (
        SourceType.OFFICIAL_WEBSITE,
        SourceReliability.PRIMARY,
        True,
    ),
    "official_company_social": (
        SourceType.PROFESSIONAL_PROFILE,
        SourceReliability.PRIMARY,
        True,
    ),
    "official_platform": (
        SourceType.OFFICIAL_STORE,
        SourceReliability.PRIMARY,
        True,
    ),
    "official_platform_authored_article": (
        SourceType.OFFICIAL_CREDITS,
        SourceReliability.PRIMARY,
        True,
    ),
    "official_publisher": (
        SourceType.OFFICIAL_WEBSITE,
        SourceReliability.PRIMARY,
        True,
    ),
    "public_professional_profile": (
        SourceType.PROFESSIONAL_PROFILE,
        SourceReliability.PRIMARY,
        True,
    ),
    "sponsored_industry_interview": (
        SourceType.FOUNDER_INTERVIEW,
        SourceReliability.PRIMARY,
        True,
    ),
    "technology_vendor_case_study_interview": (
        SourceType.FOUNDER_INTERVIEW,
        SourceReliability.PRIMARY,
        True,
    ),
}

_DIRECT_INTERVIEW_SOURCE_TYPES = frozenset(
    {
        "independent_industry_media_interview",
        "independent_media_interview",
    }
)


def load_people_batch(path: Path) -> RawPeopleBatch:
    """Load and strictly validate one raw people-research batch."""

    return _PEOPLE_BATCH_ADAPTER.validate_json(path.read_text(encoding="utf-8"))


def _classify_people_source(
    raw_type: str,
    reliability_candidate: str,
) -> tuple[SourceType, SourceReliability, bool]:
    if (
        raw_type in _DIRECT_INTERVIEW_SOURCE_TYPES
        and reliability_candidate == "primary_interview"
    ):
        return (
            SourceType.FOUNDER_INTERVIEW,
            SourceReliability.PRIMARY,
            True,
        )
    configured = _PEOPLE_SOURCE_RULES.get(raw_type)
    if configured is not None:
        return configured
    normalized_reliability = (
        "primary"
        if reliability_candidate == "primary_interview"
        else reliability_candidate
    )
    return classify_raw_source(raw_type, normalized_reliability)


def _profile_type(url: str) -> ProfileType:
    hostname = (urlsplit(url).hostname or "").casefold()
    if hostname == "linkedin.com" or hostname.endswith(".linkedin.com"):
        return ProfileType.LINKEDIN
    if hostname == "github.com" or hostname.endswith(".github.com"):
        return ProfileType.GITHUB
    if hostname == "artstation.com" or hostname.endswith(".artstation.com"):
        return ProfileType.ARTSTATION
    if hostname == "itch.io" or hostname.endswith(".itch.io"):
        return ProfileType.ITCH_IO
    return ProfileType.PROFESSIONAL_WEBSITE


def _person_connection(value: str) -> PersonConnectionLevel:
    return {
        "confirmed": PersonConnectionLevel.CONFIRMED,
        "strong_connection": PersonConnectionLevel.STRONG_CONNECTION,
        "candidate": PersonConnectionLevel.CANDIDATE,
    }[value]


def _has_level_a_mix(evidence: list[Evidence]) -> bool:
    primary_ids = {
        item.source_id
        for item in evidence
        if item.is_primary and item.reliability is SourceReliability.PRIMARY
    }
    secondary_ids = {
        item.source_id
        for item in evidence
        if item.reliability is SourceReliability.RELIABLE_SECONDARY
    }
    domains = {
        (urlsplit(item.url).hostname or "").casefold().removeprefix("www.")
        for item in evidence
    }
    return bool(primary_ids and secondary_ids and len(domains) >= 2)


def people_batch_to_bundle(
    batch: RawPeopleBatch,
    existing: RegistryBundle | None = None,
) -> tuple[RegistryBundle, PeopleIngestReport]:
    """Convert people research to C/pending records without auto-promotion."""

    existing_bundle = existing or RegistryBundle()
    known_company_ids = {company.id for company in existing_bundle.companies}
    known_game_ids = {game.id for game in existing_bundle.games}
    existing_sources = {
        normalize_url(source.url): source for source in existing_bundle.sources
    }
    used_sources: dict[str, Source] = {}
    new_games: dict[str, Game] = {}
    people: list[Person] = []
    relations: list[Relation] = []
    claims: list[Claim] = []
    warnings: list[str] = []
    reviewable_level_a_claims = 0
    source_mix_blocked_claims = 0
    people_missing_required_claims = 0
    person_claim_count = 0
    derived_relation_claims = 0
    company_relation_count = 0
    game_relation_count = 0

    def source_for(raw: RawPersonEvidence) -> Source:
        url = normalize_url(raw.exact_url)
        source = existing_sources.get(url) or used_sources.get(url)
        if source is None:
            source_type, reliability, _ = _classify_people_source(
                raw.source_type,
                raw.reliability_candidate,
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
        used_sources[url] = source
        return source

    for raw_person in batch.candidates:
        person_id = stable_id("person", raw_person.canonical_name)
        raw_claims = {claim.claim_id: claim for claim in raw_person.claims}
        if {"professional_role", "belarus_connection"} - {
            claim.predicate for claim in raw_person.claims
        }:
            people_missing_required_claims += 1
        person_claim_ids: list[str] = []
        normalized_claims: dict[str, Claim] = {}

        for raw_claim in raw_person.claims:
            evidence_items: list[Evidence] = []
            for raw_evidence in raw_claim.evidence:
                source = source_for(raw_evidence)
                evidence_source_type, evidence_reliability, is_primary = (
                    _classify_people_source(
                        raw_evidence.source_type,
                        raw_evidence.reliability_candidate,
                    )
                )
                evidence_items.append(
                    Evidence(
                        source_id=source.id,
                        url=source.url,
                        title=source.title,
                        source_type=evidence_source_type,
                        reliability=evidence_reliability,
                        published_at=source.published_at,
                        accessed_at=raw_datetime_to_utc(raw_evidence.accessed_at),
                        excerpt=raw_evidence.excerpt,
                        is_primary=is_primary
                        and evidence_reliability is SourceReliability.PRIMARY,
                    )
                )
            created_at = max(item.accessed_at for item in evidence_items)
            claim = Claim(
                id=raw_claim.claim_id,
                subject_type=EntityType.PERSON,
                subject_id=person_id,
                claim_type=(
                    ClaimType.BY_CONNECTION
                    if raw_claim.predicate == "belarus_connection"
                    else ClaimType.IDENTITY
                ),
                predicate=raw_claim.predicate,
                asserted_value={
                    "raw_confidence": raw_claim.confidence,
                    "connection_level": raw_person.connection_level,
                    "public_role": raw_person.public_role,
                },
                statement=raw_claim.statement,
                confidence=ConfidenceLevel.C,
                status=ClaimStatus.PENDING,
                evidence=evidence_items,
                created_at=created_at,
            )
            claims.append(claim)
            normalized_claims[raw_claim.claim_id] = claim
            person_claim_ids.append(claim.id)
            person_claim_count += 1
            if raw_claim.confidence == ConfidenceLevel.A.value:
                if _has_level_a_mix(evidence_items):
                    reviewable_level_a_claims += 1
                else:
                    source_mix_blocked_claims += 1

        profiles = [
            ProfessionalProfile(
                profile_type=_profile_type(raw_profile.url),
                url=normalize_url(raw_profile.url),
            )
            for raw_profile in raw_person.public_professional_profiles
        ]
        people.append(
            Person(
                id=person_id,
                display_name=raw_person.canonical_name,
                name_variants=raw_person.name_variants,
                public_role=raw_person.public_role,
                professional_profiles=profiles,
                by_connection=_person_connection(raw_person.connection_level),
                confidence=ConfidenceLevel.C,
                claim_ids=person_claim_ids,
            )
        )

        for raw_relation in raw_person.company_relations:
            company_id = stable_id("company", raw_relation.company)
            if existing is not None and company_id not in known_company_ids:
                warnings.append(
                    f"{raw_person.canonical_name}: missing company "
                    f"{raw_relation.company}"
                )
                continue
            relation_id = stable_id(
                "relation",
                f"{person_id}|{company_id}|{raw_relation.role}",
            )
            supporting = next(
                (
                    normalized_claims[claim_id]
                    for claim_id in raw_relation.claim_ids
                    if claim_id in normalized_claims
                    and raw_claims[claim_id].predicate == "professional_role"
                ),
                None,
            )
            relation_claim_ids: list[str] = []
            if supporting is not None:
                relation_claim_id = stable_id(
                    "claim",
                    f"{relation_id}|employment|{supporting.id}",
                )
                claims.append(
                    Claim(
                        id=relation_claim_id,
                        subject_type=EntityType.RELATION,
                        subject_id=relation_id,
                        claim_type=ClaimType.EMPLOYMENT,
                        predicate="employment",
                        asserted_value={
                            "company": raw_relation.company,
                            "role": raw_relation.role,
                            "period": raw_relation.period,
                            "origin_claim_id": supporting.id,
                            "raw_confidence": raw_claims[supporting.id].confidence,
                        },
                        statement=supporting.statement,
                        confidence=ConfidenceLevel.C,
                        status=ClaimStatus.PENDING,
                        evidence=supporting.evidence,
                        created_at=supporting.created_at,
                    )
                )
                relation_claim_ids.append(relation_claim_id)
                derived_relation_claims += 1
            relations.append(
                Relation(
                    id=relation_id,
                    relation_type=RelationType.PERSON_COMPANY,
                    company_id=company_id,
                    person_id=person_id,
                    role=raw_relation.role,
                    confidence=ConfidenceLevel.C,
                    claim_ids=relation_claim_ids,
                )
            )
            company_relation_count += 1

        for raw_relation in raw_person.game_relations:
            game_id = stable_id("game", raw_relation.game)
            if game_id not in known_game_ids and game_id not in new_games:
                new_games[game_id] = Game(
                    id=game_id,
                    title=raw_relation.game,
                    release_status=GameReleaseStatus.UNKNOWN,
                    confidence=ConfidenceLevel.C,
                )
            relation_id = stable_id(
                "relation",
                f"{person_id}|{game_id}|{raw_relation.role}",
            )
            supporting = next(
                (
                    normalized_claims[claim_id]
                    for claim_id in raw_relation.claim_ids
                    if claim_id in normalized_claims
                    and raw_claims[claim_id].predicate == "professional_role"
                ),
                None,
            )
            direct_credit = (
                "no individual development credit asserted"
                not in raw_relation.role.casefold()
                and any(
                    label in raw_relation.role.casefold()
                    for label in ("director", "composer")
                )
            )
            relation_claim_ids = []
            if supporting is not None and direct_credit:
                relation_claim_id = stable_id(
                    "claim",
                    f"{relation_id}|authorship|{supporting.id}",
                )
                claims.append(
                    Claim(
                        id=relation_claim_id,
                        subject_type=EntityType.RELATION,
                        subject_id=relation_id,
                        claim_type=ClaimType.AUTHORSHIP,
                        predicate="authorship",
                        asserted_value={
                            "game": raw_relation.game,
                            "role": raw_relation.role,
                            "origin_claim_id": supporting.id,
                            "raw_confidence": raw_claims[supporting.id].confidence,
                        },
                        statement=supporting.statement,
                        confidence=ConfidenceLevel.C,
                        status=ClaimStatus.PENDING,
                        evidence=supporting.evidence,
                        created_at=supporting.created_at,
                    )
                )
                relation_claim_ids.append(relation_claim_id)
                derived_relation_claims += 1
            relations.append(
                Relation(
                    id=relation_id,
                    relation_type=RelationType.PERSON_GAME,
                    game_id=game_id,
                    person_id=person_id,
                    role=raw_relation.role,
                    confidence=ConfidenceLevel.C,
                    claim_ids=relation_claim_ids,
                )
            )
            game_relation_count += 1

    result = RegistryBundle(
        games=sorted(new_games.values(), key=lambda item: item.id),
        people=sorted(people, key=lambda item: item.id),
        relations=sorted(relations, key=lambda item: item.id),
        claims=sorted(claims, key=lambda item: item.id),
        sources=sorted(used_sources.values(), key=lambda item: item.id),
    )
    report = PeopleIngestReport(
        people=len(result.people),
        person_claims=person_claim_count,
        derived_relation_claims=derived_relation_claims,
        company_relations=company_relation_count,
        game_relations=game_relation_count,
        new_games=len(result.games),
        sources=len(result.sources),
        reviewable_level_a_claims=reviewable_level_a_claims,
        source_mix_blocked_claims=source_mix_blocked_claims,
        people_missing_required_claims=people_missing_required_claims,
        warnings=tuple(warnings),
    )
    return result, report


__all__ = [
    "PeopleIngestReport",
    "RawPeopleBatch",
    "RawPersonCandidate",
    "load_people_batch",
    "people_batch_to_bundle",
]
