"""Strict structured-output contracts for registry research agents."""

from __future__ import annotations

import re
from collections.abc import Iterable
from enum import StrEnum
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

Identifier = Annotated[
    str,
    Field(
        min_length=3,
        max_length=160,
        pattern=r"^[a-z][a-z0-9]*(?:[._:-][a-z0-9]+)*$",
    ),
]
ShortText = Annotated[str, Field(min_length=1, max_length=300)]
LongText = Annotated[str, Field(min_length=1, max_length=2_000)]
IsoDateTime = Annotated[
    str,
    Field(
        pattern=(
            r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
            r"(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
        )
    ),
]
IsoDate = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]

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
_SECRET_PATTERN = re.compile(
    r"(?:sk-[a-z0-9_-]{12,}|api[_-]?key\s*[:=]|bearer\s+[a-z0-9._-]{12,})",
    flags=re.IGNORECASE,
)
_EMAIL_PATTERN = re.compile(
    r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+"
)
_PHONE_PATTERN = re.compile(r"(?:\+\d{1,3}[\s().-]*)?(?:\d[\s().-]*){9,}")


class StrictOutputModel(BaseModel):
    """Pydantic defaults compatible with strict Structured Outputs."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )


class AgentEntityType(StrEnum):
    """Entity kinds proposed by specialists."""

    COMPANY = "company"
    LEGAL_ENTITY = "legal_entity"
    GAME = "game"
    PERSON = "person"
    RELATION = "relation"
    CONTACT = "contact"


class CandidateStatus(StrEnum):
    """Whether the candidate is publishable or still needs review."""

    PROPOSED = "proposed"
    REJECTED = "rejected"
    NEEDS_REVIEW = "needs_review"


class ConfidenceLevel(StrEnum):
    """Claim confidence aligned with the registry A/B/C scale."""

    A = "A"
    B = "B"
    C = "C"


class ClaimPredicate(StrEnum):
    """Allowlisted claim predicates at the agent boundary."""

    BELARUS_CONNECTION = "belarus_connection"
    GAME_DEVELOPMENT_RELEVANCE = "game_development_relevance"
    COMPANY_GAME_ROLE = "company_game_role"
    IDENTITY_MATCH = "identity_match"
    CURRENT_STATUS = "current_status"
    CONTACT_IS_PUBLIC_BUSINESS_CHANNEL = "contact_is_public_business_channel"
    EMPLOYMENT = "employment"
    LEGAL_IDENTITY = "legal_identity"
    RELOCATED_FROM = "relocated_from"
    SPIN_OFF_FROM = "spin_off_from"
    OTHER = "other"


class SourceType(StrEnum):
    """Public professional source families allowed for evidence."""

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
    """Source reliability used to derive confidence."""

    PRIMARY = "primary"
    RELIABLE_SECONDARY = "reliable_secondary"
    SUPPLEMENTARY = "supplementary"


class AcquisitionMethod(StrEnum):
    """Lawful acquisition methods accepted by the registry."""

    MANUAL = "manual"
    OFFICIAL_API = "official_api"
    PERMITTED_SEARCH = "permitted_search"
    PUBLIC_WEB = "public_web"


class ContactChannel(StrEnum):
    """Allowlisted public business contact channels."""

    CORPORATE_EMAIL = "corporate_email"
    CONTACT_FORM = "contact_form"
    WORK_EMAIL = "work_email"
    LINKEDIN = "linkedin"
    PROFESSIONAL_WEBSITE = "professional_website"
    GITHUB = "github"
    ARTSTATION = "artstation"
    ITCH_IO = "itch_io"


class RejectionReason(StrEnum):
    """Reasons for retaining a redacted rejection audit record."""

    AMBIGUOUS_IDENTITY = "ambiguous_identity"
    DUPLICATE = "duplicate"
    FALSE_POSITIVE = "false_positive"
    FORBIDDEN_SOURCE = "forbidden_source"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    SENSITIVE_PERSONAL_DATA = "sensitive_personal_data"
    TOS_OR_ROBOTS = "tos_or_robots"


def _validate_public_url(value: str) -> str:
    parsed = urlsplit(value)
    hostname = (parsed.hostname or "").casefold()
    if parsed.scheme not in {"http", "https"} or not hostname:
        raise ValueError("a public HTTP(S) URL is required")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URL credentials are forbidden")
    if hostname in _FORBIDDEN_SOURCE_HOSTS or any(
        hostname.endswith(f".{domain}") for domain in _FORBIDDEN_SOURCE_HOSTS
    ):
        raise ValueError("data brokers and leak hosts are forbidden")
    return value


def _validate_business_email(value: str) -> str:
    normalized = value.casefold()
    local, separator, domain = normalized.rpartition("@")
    if (
        _EMAIL_PATTERN.fullmatch(value) is None
        or not separator
        or not local
        or "." not in domain
        or " " in normalized
        or domain in _CONSUMER_EMAIL_DOMAINS
    ):
        raise ValueError("a public business-domain email is required")
    return normalized


class AgentAttribute(StrictOutputModel):
    """One source-backed normalized attribute without an open-ended object."""

    name: Annotated[str, Field(min_length=1, max_length=80)]
    value: ShortText
    observed_at: IsoDate | None


class AgentEntity(StrictOutputModel):
    """Candidate entity proposed for deterministic normalization."""

    entity_id: Identifier
    entity_type: AgentEntityType
    canonical_name: ShortText
    aliases: list[ShortText]
    country_codes: list[Annotated[str, Field(pattern=r"^[A-Z]{2}$")]]
    official_url: Annotated[str, Field(max_length=2_048)] | None
    status: CandidateStatus
    attributes: list[AgentAttribute]

    @field_validator("official_url")
    @classmethod
    def validate_official_url(cls, value: str | None) -> str | None:
        """Allow only credential-free public URLs."""

        return None if value is None else _validate_public_url(value)

    @model_validator(mode="after")
    def validate_aliases(self) -> Self:
        """Reject duplicate aliases after case-insensitive normalization."""

        normalized = [alias.casefold() for alias in self.aliases]
        if len(normalized) != len(set(normalized)):
            raise ValueError("entity aliases must be unique")
        return self


class AgentClaim(StrictOutputModel):
    """One claim with explicit evidence references and confidence."""

    claim_id: Identifier
    subject_entity_id: Identifier
    predicate: ClaimPredicate
    object_entity_id: Identifier | None
    value: LongText | None
    status: CandidateStatus
    confidence: ConfidenceLevel
    evidence_ids: list[Identifier]
    valid_from: IsoDate | None
    valid_to: IsoDate | None
    rationale: LongText

    @model_validator(mode="after")
    def validate_shape(self) -> Self:
        """Require one object form, evidence, and a valid time interval."""

        if (self.object_entity_id is None) == (self.value is None):
            raise ValueError("exactly one of object_entity_id and value is required")
        if not self.evidence_ids:
            raise ValueError("every claim requires at least one evidence record")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("claim evidence_ids must be unique")
        if (
            self.valid_from is not None
            and self.valid_to is not None
            and self.valid_from > self.valid_to
        ):
            raise ValueError("valid_from must not be after valid_to")
        return self


class AgentEvidence(StrictOutputModel):
    """Auditable evidence from one lawful public professional source."""

    evidence_id: Identifier
    source_url: Annotated[str, Field(min_length=8, max_length=2_048)]
    archived_url: Annotated[str, Field(min_length=8, max_length=2_048)] | None
    source_title: ShortText
    publisher: ShortText
    source_type: SourceType
    reliability: SourceReliability
    published_at: IsoDateTime | None
    accessed_at: IsoDateTime
    excerpt: Annotated[str, Field(min_length=1, max_length=1_500)]
    independence_key: Annotated[str, Field(min_length=1, max_length=160)]
    supports_claim_ids: list[Identifier]
    acquisition_method: AcquisitionMethod
    public_professional: Literal[True]
    tos_robots_checked: Literal[True]

    @field_validator("source_url", "archived_url")
    @classmethod
    def validate_source_url(cls, value: str | None) -> str | None:
        """Reject non-public, credential-bearing, and forbidden source URLs."""

        return None if value is None else _validate_public_url(value)

    @field_validator("excerpt")
    @classmethod
    def reject_secrets(cls, value: str) -> str:
        """Prevent accidental credential material in evidence excerpts."""

        if _SECRET_PATTERN.search(value):
            raise ValueError("secret-like material is forbidden")
        return value

    @field_validator("supports_claim_ids")
    @classmethod
    def validate_claim_ids(cls, value: list[str]) -> list[str]:
        """Reject duplicate evidence links."""

        if len(value) != len(set(value)):
            raise ValueError("supports_claim_ids must be unique")
        return value


class AgentPublicContact(StrictOutputModel):
    """A contact deliberately published for professional communication."""

    contact_id: Identifier
    owner_entity_id: Identifier
    channel_type: ContactChannel
    value: Annotated[str, Field(min_length=3, max_length=2_048)]
    business_purpose: ShortText
    source_evidence_id: Identifier
    published_by_subject: Literal[True]
    do_not_contact: bool

    @model_validator(mode="after")
    def validate_value(self) -> Self:
        """Validate email domains or public profile/contact URLs."""

        if self.channel_type in {
            ContactChannel.CORPORATE_EMAIL,
            ContactChannel.WORK_EMAIL,
        }:
            _validate_business_email(self.value)
        else:
            _validate_public_url(self.value)
        return self


class AgentRejection(StrictOutputModel):
    """Redacted audit record for a candidate that must not be published."""

    rejection_id: Identifier
    reason: RejectionReason
    summary: LongText
    evidence_ids: list[Identifier]

    @field_validator("summary")
    @classmethod
    def reject_sensitive_summary(cls, value: str) -> str:
        """Keep rejection logs useful without retaining credential material."""

        if (
            _SECRET_PATTERN.search(value)
            or _EMAIL_PATTERN.search(value)
            or _PHONE_PATTERN.search(value)
        ):
            raise ValueError("sensitive values are forbidden in rejection summaries")
        return value


class AgentBatch(StrictOutputModel):
    """Complete strict output returned by every manager or specialist."""

    schema_version: Literal["1.0"]
    batch_id: Identifier
    run_id: Identifier
    producer_agent_id: Identifier
    generated_at: IsoDateTime
    entities: list[AgentEntity]
    claims: list[AgentClaim]
    evidence: list[AgentEvidence]
    public_contacts: list[AgentPublicContact]
    rejections: list[AgentRejection]
    warnings: list[ShortText]

    @model_validator(mode="after")
    def validate_graph(self) -> Self:
        """Enforce IDs, references, evidence symmetry, and level-A source mix."""

        entity_ids = self._unique_ids(
            (entity.entity_id for entity in self.entities), "entities"
        )
        claim_ids = self._unique_ids(
            (claim.claim_id for claim in self.claims), "claims"
        )
        evidence_ids = self._unique_ids(
            (item.evidence_id for item in self.evidence), "evidence"
        )
        self._unique_ids(
            (contact.contact_id for contact in self.public_contacts),
            "public_contacts",
        )
        self._unique_ids(
            (rejection.rejection_id for rejection in self.rejections),
            "rejections",
        )

        evidence_by_id = {item.evidence_id: item for item in self.evidence}
        for claim in self.claims:
            if claim.subject_entity_id not in entity_ids:
                raise ValueError("claim subject_entity_id is unknown")
            if (
                claim.object_entity_id is not None
                and claim.object_entity_id not in entity_ids
            ):
                raise ValueError("claim object_entity_id is unknown")
            missing = set(claim.evidence_ids) - evidence_ids
            if missing:
                raise ValueError("claim contains unknown evidence_ids")
            for evidence_id in claim.evidence_ids:
                if claim.claim_id not in evidence_by_id[evidence_id].supports_claim_ids:
                    raise ValueError("claim/evidence links must be symmetric")
            if claim.confidence is ConfidenceLevel.A:
                self._validate_level_a(claim, evidence_by_id)

        for item in self.evidence:
            if set(item.supports_claim_ids) - claim_ids:
                raise ValueError("evidence contains unknown supports_claim_ids")
            for claim_id in item.supports_claim_ids:
                claim = next(
                    claim for claim in self.claims if claim.claim_id == claim_id
                )
                if item.evidence_id not in claim.evidence_ids:
                    raise ValueError("claim/evidence links must be symmetric")

        normalized_contacts: set[tuple[str, str]] = set()
        for contact in self.public_contacts:
            if contact.owner_entity_id not in entity_ids:
                raise ValueError("contact owner_entity_id is unknown")
            if contact.source_evidence_id not in evidence_ids:
                raise ValueError("contact source_evidence_id is unknown")
            key = (contact.channel_type.value, contact.value.casefold())
            if key in normalized_contacts:
                raise ValueError("duplicate public contact")
            normalized_contacts.add(key)

        for rejection in self.rejections:
            if set(rejection.evidence_ids) - evidence_ids:
                raise ValueError("rejection contains unknown evidence_ids")
        return self

    @staticmethod
    def _unique_ids(values: Iterable[str], label: str) -> set[str]:
        identifiers = list(values)
        if len(identifiers) != len(set(identifiers)):
            raise ValueError(f"duplicate IDs in {label}")
        return set(identifiers)

    @staticmethod
    def _validate_level_a(
        claim: AgentClaim,
        evidence_by_id: dict[str, AgentEvidence],
    ) -> None:
        evidence = [evidence_by_id[item] for item in claim.evidence_ids]
        independence_keys = {item.independence_key.casefold() for item in evidence}
        reliabilities = {item.reliability for item in evidence}
        if len(independence_keys) < 2:
            raise ValueError("level A requires two independent sources")
        if not {
            SourceReliability.PRIMARY,
            SourceReliability.RELIABLE_SECONDARY,
        }.issubset(reliabilities):
            raise ValueError("level A requires primary and reliable secondary sources")


class SpecialistTask(StrictOutputModel):
    """Strict input passed by the manager to a specialist-as-tool."""

    objective: LongText
    seed_entity_ids: list[Identifier]
    known_facts: list[LongText]
    required_claim_ids: list[Identifier]


__all__ = [
    "AcquisitionMethod",
    "AgentAttribute",
    "AgentBatch",
    "AgentClaim",
    "AgentEntity",
    "AgentEntityType",
    "AgentEvidence",
    "AgentPublicContact",
    "AgentRejection",
    "CandidateStatus",
    "ClaimPredicate",
    "ConfidenceLevel",
    "ContactChannel",
    "RejectionReason",
    "SourceReliability",
    "SourceType",
    "SpecialistTask",
]
