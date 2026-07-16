"""Strict data models for the evidence-first registry."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    model_validator,
)

_FORBIDDEN_SOURCE_HOSTS = frozenset(
    {
        "apollo.io",
        "clearbit.com",
        "hunter.io",
        "pastebin.com",
        "people-data-labs.com",
        "rocketreach.co",
        "seamless.ai",
        "zoominfo.com",
    }
)
_CONSUMER_EMAIL_DOMAINS = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "hotmail.com",
        "icloud.com",
        "mail.ru",
        "outlook.com",
        "proton.me",
        "protonmail.com",
        "yahoo.com",
        "yandex.by",
        "yandex.com",
        "yandex.ru",
    }
)


def _to_utc(value: datetime) -> datetime:
    """Reject naive datetimes and normalize aware datetimes to UTC."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must include a UTC offset")
    return value.astimezone(UTC)


def _validate_http_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("a public HTTP(S) URL is required")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URLs containing credentials are not allowed")
    hostname = (parsed.hostname or "").casefold()
    if hostname in _FORBIDDEN_SOURCE_HOSTS or any(
        hostname.endswith(f".{domain}") for domain in _FORBIDDEN_SOURCE_HOSTS
    ):
        raise ValueError("data-broker and leak-host URLs are not allowed")
    return value


def _normalize_country_code(value: str) -> str:
    normalized = value.upper()
    if not re.fullmatch(r"[A-Z]{2}", normalized):
        raise ValueError("country code must be ISO 3166-1 alpha-2")
    return normalized


def _validate_email(value: str) -> str:
    if not re.fullmatch(
        r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
        r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
        r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+",
        value,
    ):
        raise ValueError("invalid business email address")
    normalized = value.lower()
    domain = normalized.rpartition("@")[2]
    if domain in _CONSUMER_EMAIL_DOMAINS:
        raise ValueError("a public business-domain email is required")
    return normalized


UTCDateTime = Annotated[datetime, AfterValidator(_to_utc)]
Identifier = Annotated[
    str,
    Field(
        min_length=1,
        max_length=160,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$",
    ),
]
NonEmptyString = Annotated[str, Field(min_length=1, max_length=2_000)]
ShortString = Annotated[str, Field(min_length=1, max_length=300)]
HttpUrlString = Annotated[
    str,
    Field(min_length=8, max_length=2_048),
    AfterValidator(_validate_http_url),
]
CountryCode = Annotated[str, AfterValidator(_normalize_country_code)]
EmailAddress = Annotated[
    str,
    Field(min_length=3, max_length=320),
    AfterValidator(_validate_email),
]


class StrictModel(BaseModel):
    """Project-wide Pydantic defaults."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
        validate_default=True,
    )


class ConfidenceLevel(StrEnum):
    """Registry confidence levels from the research specification."""

    A = "A"
    B = "B"
    C = "C"
    VERIFIED = "A"
    PROBABLE = "B"
    LEAD = "C"


class CompanyConnectionType(StrEnum):
    BY_BASED = "BY-based"
    BY_ORIGIN = "BY-origin"
    BY_FOUNDED_ABROAD = "BY-founded-abroad"
    BY_CONNECTED = "BY-connected"


class CompanyType(StrEnum):
    GAME_DEVELOPER = "game_developer"
    INDIE_TEAM = "indie_team"
    CO_DEVELOPMENT = "co_development"
    GAME_ART = "game_art"
    GAME_AUDIO = "game_audio"
    GAME_QA = "game_qa"
    GAME_TECHNOLOGY = "game_technology"
    PUBLISHER = "publisher"
    ESPORTS = "esports"
    GAMBLING = "gambling"
    GAMES_MEDIA = "games_media"
    OTHER = "other"


class CompanyStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    ACQUIRED = "acquired"
    DISSOLVED = "dissolved"
    UNKNOWN = "unknown"


class LegalEntityStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    DISSOLVED = "dissolved"
    UNKNOWN = "unknown"


class GameReleaseStatus(StrEnum):
    ANNOUNCED = "announced"
    EARLY_ACCESS = "early_access"
    RELEASED = "released"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


class PersonConnectionLevel(StrEnum):
    CONFIRMED = "confirmed"
    STRONG_CONNECTION = "strong_connection"
    CANDIDATE = "candidate"


class RelationType(StrEnum):
    COMPANY_GAME = "company_game"
    PERSON_COMPANY = "person_company"
    PERSON_GAME = "person_game"
    COMPANY_COMPANY = "company_company"


class ContactType(StrEnum):
    """Allowlisted public professional contact channels."""

    CORPORATE_EMAIL = "corporate_email"
    CONTACT_FORM = "contact_form"
    WORK_EMAIL = "work_email"
    LINKEDIN = "linkedin"
    PROFESSIONAL_WEBSITE = "professional_website"
    GITHUB = "github"
    ARTSTATION = "artstation"
    ITCH_IO = "itch_io"


class ProfileType(StrEnum):
    LINKEDIN = "linkedin"
    PROFESSIONAL_WEBSITE = "professional_website"
    GITHUB = "github"
    ARTSTATION = "artstation"
    ITCH_IO = "itch_io"


class SourceType(StrEnum):
    OFFICIAL_WEBSITE = "official_website"
    GOVERNMENT_REGISTRY = "government_registry"
    OFFICIAL_STORE = "official_store"
    OFFICIAL_CREDITS = "official_credits"
    FOUNDER_INTERVIEW = "founder_interview"
    INDUSTRY_DATABASE = "industry_database"
    INDUSTRY_MEDIA = "industry_media"
    PROFESSIONAL_PROFILE = "professional_profile"
    CONFERENCE = "conference"
    WEB_ARCHIVE = "web_archive"
    OTHER_PUBLIC = "other_public"


class SourceReliability(StrEnum):
    PRIMARY = "primary"
    RELIABLE_SECONDARY = "reliable_secondary"
    SUPPLEMENTARY = "supplementary"


class EntityType(StrEnum):
    COMPANY = "company"
    LEGAL_ENTITY = "legal_entity"
    GAME = "game"
    PERSON = "person"
    RELATION = "relation"
    CONTACT = "contact"


class ClaimType(StrEnum):
    BY_CONNECTION = "by_connection"
    INDUSTRY_RELEVANCE = "industry_relevance"
    IDENTITY = "identity"
    AUTHORSHIP = "authorship"
    LEGAL_IDENTITY = "legal_identity"
    EMPLOYMENT = "employment"
    CONTACT_PUBLICATION = "contact_publication"
    STATUS = "status"
    OTHER = "other"


class ClaimStatus(StrEnum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"
    CONFLICTED = "conflicted"


class MergeDecision(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"


class SearchStatus(StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"


class GeoLocation(StrictModel):
    country_code: CountryCode
    city: ShortString | None = None
    valid_from: date | None = None
    valid_to: date | None = None

    @model_validator(mode="after")
    def validate_period(self) -> GeoLocation:
        if (
            self.valid_from is not None
            and self.valid_to is not None
            and self.valid_from > self.valid_to
        ):
            raise ValueError("valid_from must not be after valid_to")
        return self


class ProfessionalProfile(StrictModel):
    profile_type: ProfileType
    url: HttpUrlString


class Evidence(StrictModel):
    """A source snapshot embedded into a claim at extraction time."""

    source_id: Identifier
    url: HttpUrlString
    title: ShortString
    source_type: SourceType
    reliability: SourceReliability
    published_at: UTCDateTime | None = None
    accessed_at: UTCDateTime
    excerpt: Annotated[str, Field(min_length=1, max_length=2_000)]
    is_primary: bool = False


class Source(StrictModel):
    id: Identifier
    url: HttpUrlString
    title: ShortString
    source_type: SourceType
    reliability: SourceReliability
    publisher: ShortString | None = None
    archived_url: HttpUrlString | None = None
    published_at: UTCDateTime | None = None
    accessed_at: UTCDateTime
    language: Annotated[str, Field(min_length=2, max_length=16)] | None = None
    is_public: Literal[True] = True


class Company(StrictModel):
    id: Identifier
    name: ShortString
    aliases: list[ShortString] = Field(default_factory=list)
    company_type: CompanyType
    status: CompanyStatus
    founded_at: UTCDateTime | None = None
    closed_at: UTCDateTime | None = None
    current_geographies: list[GeoLocation] = Field(default_factory=list)
    historical_geographies: list[GeoLocation] = Field(default_factory=list)
    website: HttpUrlString | None = None
    by_connection: CompanyConnectionType
    confidence: ConfidenceLevel
    claim_ids: list[Identifier] = Field(default_factory=list)
    created_at: UTCDateTime
    updated_at: UTCDateTime

    @model_validator(mode="after")
    def validate_dates(self) -> Company:
        if (
            self.founded_at is not None
            and self.closed_at is not None
            and self.founded_at > self.closed_at
        ):
            raise ValueError("founded_at must not be after closed_at")
        if self.created_at > self.updated_at:
            raise ValueError("created_at must not be after updated_at")
        return self


class LegalEntity(StrictModel):
    id: Identifier
    company_id: Identifier
    legal_name: ShortString
    country_code: CountryCode
    registration_number: ShortString | None = None
    valid_from: UTCDateTime | None = None
    valid_to: UTCDateTime | None = None
    status: LegalEntityStatus
    confidence: ConfidenceLevel
    claim_ids: list[Identifier] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_period(self) -> LegalEntity:
        if (
            self.valid_from is not None
            and self.valid_to is not None
            and self.valid_from > self.valid_to
        ):
            raise ValueError("valid_from must not be after valid_to")
        return self


class Game(StrictModel):
    id: Identifier
    title: ShortString
    aliases: list[ShortString] = Field(default_factory=list)
    platforms: list[ShortString] = Field(default_factory=list)
    release_at: UTCDateTime | None = None
    release_status: GameReleaseStatus
    store_ids: dict[ShortString, ShortString] = Field(default_factory=dict)
    official_url: HttpUrlString | None = None
    confidence: ConfidenceLevel
    claim_ids: list[Identifier] = Field(default_factory=list)


class Person(StrictModel):
    id: Identifier
    display_name: ShortString
    name_variants: list[ShortString] = Field(default_factory=list)
    specializations: list[ShortString] = Field(default_factory=list)
    public_role: ShortString | None = None
    professional_profiles: list[ProfessionalProfile] = Field(default_factory=list)
    by_connection: PersonConnectionLevel
    confidence: ConfidenceLevel
    claim_ids: list[Identifier] = Field(default_factory=list)


class Relation(StrictModel):
    id: Identifier
    relation_type: RelationType
    company_id: Identifier | None = None
    game_id: Identifier | None = None
    person_id: Identifier | None = None
    related_company_id: Identifier | None = None
    role: ShortString
    started_at: UTCDateTime | None = None
    ended_at: UTCDateTime | None = None
    confidence: ConfidenceLevel
    claim_ids: list[Identifier] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_endpoints(self) -> Relation:
        expected = {
            RelationType.COMPANY_GAME: (True, True, False, False),
            RelationType.PERSON_COMPANY: (True, False, True, False),
            RelationType.PERSON_GAME: (False, True, True, False),
            RelationType.COMPANY_COMPANY: (True, False, False, True),
        }[self.relation_type]
        actual = tuple(
            item is not None
            for item in (
                self.company_id,
                self.game_id,
                self.person_id,
                self.related_company_id,
            )
        )
        if actual != expected:
            raise ValueError("relation endpoints do not match relation_type")
        if (
            self.relation_type is RelationType.COMPANY_COMPANY
            and self.company_id == self.related_company_id
        ):
            raise ValueError("company cannot be related to itself")
        if (
            self.started_at is not None
            and self.ended_at is not None
            and self.started_at > self.ended_at
        ):
            raise ValueError("started_at must not be after ended_at")
        return self


class Contact(StrictModel):
    id: Identifier
    company_id: Identifier | None = None
    person_id: Identifier | None = None
    channel_type: ContactType
    value: Annotated[str, Field(min_length=3, max_length=2_048)]
    business_purpose: ShortString
    verified_at: UTCDateTime
    source_id: Identifier
    source_url: HttpUrlString
    do_not_contact: bool = False
    confidence: ConfidenceLevel
    claim_ids: list[Identifier] = Field(default_factory=list)
    is_public: Literal[True] = True

    @model_validator(mode="after")
    def validate_public_contact(self) -> Contact:
        if (self.company_id is None) == (self.person_id is None):
            raise ValueError("exactly one contact owner is required")
        if self.channel_type in {
            ContactType.CORPORATE_EMAIL,
            ContactType.WORK_EMAIL,
        }:
            object.__setattr__(self, "value", _validate_email(self.value))
        else:
            object.__setattr__(self, "value", _validate_http_url(self.value))
            hostname = (urlsplit(self.value).hostname or "").lower()
            required_domains = {
                ContactType.LINKEDIN: "linkedin.com",
                ContactType.GITHUB: "github.com",
                ContactType.ARTSTATION: "artstation.com",
                ContactType.ITCH_IO: "itch.io",
            }
            required_domain = required_domains.get(self.channel_type)
            if required_domain is not None and not (
                hostname == required_domain or hostname.endswith(f".{required_domain}")
            ):
                raise ValueError(
                    f"{self.channel_type.value} contact must use {required_domain}"
                )
        return self


class Claim(StrictModel):
    id: Identifier
    subject_type: EntityType
    subject_id: Identifier
    claim_type: ClaimType
    predicate: ShortString
    asserted_value: JsonValue | None = None
    statement: NonEmptyString
    confidence: ConfidenceLevel
    status: ClaimStatus
    evidence: list[Evidence] = Field(min_length=1)
    created_at: UTCDateTime
    reviewed_at: UTCDateTime | None = None
    reviewed_by: ShortString | None = None
    independent_reviewed_at: UTCDateTime | None = None
    independent_reviewed_by: ShortString | None = None

    @model_validator(mode="after")
    def validate_review(self) -> Claim:
        if self.status is ClaimStatus.VERIFIED:
            if self.reviewed_at is None or self.reviewed_by is None:
                raise ValueError("verified claims require review metadata")
            if self.confidence is not ConfidenceLevel.A:
                raise ValueError("verified status requires confidence A")
        if self.confidence is ConfidenceLevel.A:
            if self.status is not ClaimStatus.VERIFIED:
                raise ValueError("confidence A requires verified status")
            primary_sources = {
                item.source_id
                for item in self.evidence
                if item.is_primary and item.reliability is SourceReliability.PRIMARY
            }
            secondary_sources = {
                item.source_id
                for item in self.evidence
                if item.reliability is SourceReliability.RELIABLE_SECONDARY
            }
            independent_pair = any(
                primary != secondary
                for primary in primary_sources
                for secondary in secondary_sources
            )
            if not independent_pair:
                raise ValueError(
                    "confidence A requires unique primary and reliable-secondary "
                    "evidence"
                )
        if self.reviewed_at is not None and self.reviewed_at < self.created_at:
            raise ValueError("reviewed_at must not be before created_at")
        independent_fields = (
            self.independent_reviewed_at,
            self.independent_reviewed_by,
        )
        if (independent_fields[0] is None) != (independent_fields[1] is None):
            raise ValueError("independent review fields must be supplied together")
        if self.status is ClaimStatus.CONFLICTED and (
            self.reviewed_at is None
            or self.reviewed_by is None
            or independent_fields[0] is None
        ):
            raise ValueError("conflicted claims require initial and independent review")
        if independent_fields[0] is not None and (
            self.reviewed_at is None or self.reviewed_by is None
        ):
            raise ValueError("independent review requires initial review metadata")
        if (
            self.independent_reviewed_at is not None
            and self.reviewed_at is not None
            and self.independent_reviewed_at < self.reviewed_at
        ):
            raise ValueError("independent review must not predate the first review")
        if (
            self.independent_reviewed_by is not None
            and self.reviewed_by is not None
            and self.independent_reviewed_by.casefold() == self.reviewed_by.casefold()
        ):
            raise ValueError("independent reviewer must differ from first reviewer")
        return self


class MergeLog(StrictModel):
    id: Identifier
    entity_type: EntityType
    duplicate_id: Identifier
    canonical_id: Identifier
    decision: MergeDecision
    reason: NonEmptyString
    decided_at: UTCDateTime
    decided_by: ShortString | None = None
    manual_review: bool = False

    @model_validator(mode="after")
    def validate_decision(self) -> MergeLog:
        if self.duplicate_id == self.canonical_id:
            raise ValueError("duplicate_id and canonical_id must differ")
        if self.decision is MergeDecision.APPROVED and (
            not self.manual_review or self.decided_by is None
        ):
            raise ValueError("approved merges require an identified manual review")
        return self


class SearchLog(StrictModel):
    id: Identifier
    query: NonEmptyString
    language: Annotated[str, Field(min_length=2, max_length=16)]
    source_family: ShortString
    status: SearchStatus
    started_at: UTCDateTime
    finished_at: UTCDateTime | None = None
    result_urls: list[HttpUrlString] = Field(default_factory=list)
    agent_name: ShortString
    error: NonEmptyString | None = None

    @model_validator(mode="after")
    def validate_run(self) -> SearchLog:
        if self.finished_at is not None and self.finished_at < self.started_at:
            raise ValueError("finished_at must not be before started_at")
        if self.status is SearchStatus.COMPLETED and self.error is not None:
            raise ValueError("completed searches cannot contain an error")
        return self


class RegistryBundle(StrictModel):
    """One validated, importable unit of registry data."""

    companies: list[Company] = Field(default_factory=list)
    legal_entities: list[LegalEntity] = Field(default_factory=list)
    games: list[Game] = Field(default_factory=list)
    people: list[Person] = Field(default_factory=list)
    relations: list[Relation] = Field(default_factory=list)
    contacts: list[Contact] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    merge_log: list[MergeLog] = Field(default_factory=list)
    search_log: list[SearchLog] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_unique_ids(self) -> RegistryBundle:
        for field_name in type(self).model_fields:
            records = getattr(self, field_name)
            identifiers = [record.id for record in records]
            if len(identifiers) != len(set(identifiers)):
                raise ValueError(f"duplicate IDs in {field_name}")
        return self


DATASET_MODEL_TYPES: dict[str, type[StrictModel]] = {
    "companies": Company,
    "legal_entities": LegalEntity,
    "games": Game,
    "people": Person,
    "relations": Relation,
    "contacts": Contact,
    "claims": Claim,
    "sources": Source,
    "merge_log": MergeLog,
    "search_log": SearchLog,
}

DATASET_NAMES: tuple[str, ...] = tuple(DATASET_MODEL_TYPES)

__all__ = [
    "DATASET_MODEL_TYPES",
    "DATASET_NAMES",
    "Claim",
    "ClaimStatus",
    "ClaimType",
    "Company",
    "CompanyConnectionType",
    "CompanyStatus",
    "CompanyType",
    "ConfidenceLevel",
    "Contact",
    "ContactType",
    "EntityType",
    "Evidence",
    "Game",
    "GameReleaseStatus",
    "GeoLocation",
    "LegalEntity",
    "LegalEntityStatus",
    "MergeDecision",
    "MergeLog",
    "Person",
    "PersonConnectionLevel",
    "ProfessionalProfile",
    "ProfileType",
    "RegistryBundle",
    "Relation",
    "RelationType",
    "SearchLog",
    "SearchStatus",
    "Source",
    "SourceReliability",
    "SourceType",
    "UTCDateTime",
]
