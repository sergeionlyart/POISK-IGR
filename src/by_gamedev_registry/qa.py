"""Deterministic quality checks and measurable pilot acceptance gates."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any
from urllib.parse import urlsplit

from .exporter import filter_verified
from .models import (
    Claim,
    ClaimStatus,
    ClaimType,
    CompanyType,
    ConfidenceLevel,
    EntityType,
    Identifier,
    PersonConnectionLevel,
    RegistryBundle,
    Relation,
    RelationType,
    ShortString,
    SourceReliability,
    StrictModel,
    UTCDateTime,
)
from .normalization import EntityLabel, find_merge_suggestions
from .policy import is_allowed_contact_type, is_plausible_corporate_email


class Severity(StrEnum):
    """QA issue severity."""

    ERROR = "error"
    WARNING = "warning"


class ManualReview(StrictModel):
    """One independently sampled level-A claim and its correctness outcome."""

    id: Identifier
    claim_id: Identifier
    reviewer: ShortString
    reviewed_at: UTCDateTime
    correct: bool
    notes: ShortString | None = None


@dataclass(frozen=True, slots=True)
class QAIssue:
    """One actionable issue tied to a record when possible."""

    code: str
    severity: Severity
    dataset: str
    record_id: str | None
    message: str


@dataclass(frozen=True, slots=True)
class QAMetric:
    """One acceptance metric with its exact evidence counts."""

    name: str
    numerator: int
    denominator: int
    value: float
    threshold: str
    passed: bool


@dataclass(frozen=True, slots=True)
class QAReport:
    """Serializable result of a deterministic registry audit."""

    issues: tuple[QAIssue, ...]
    metrics: tuple[QAMetric, ...]

    @property
    def passed(self) -> bool:
        return not any(
            issue.severity is Severity.ERROR for issue in self.issues
        ) and all(metric.passed for metric in self.metrics)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "issues": [asdict(issue) for issue in self.issues],
            "metrics": [asdict(metric) for metric in self.metrics],
        }


_KEY_CLAIMS: dict[EntityType, frozenset[ClaimType]] = {
    EntityType.COMPANY: frozenset(
        {
            ClaimType.BY_CONNECTION,
            ClaimType.INDUSTRY_RELEVANCE,
            ClaimType.STATUS,
        }
    ),
    EntityType.LEGAL_ENTITY: frozenset({ClaimType.LEGAL_IDENTITY, ClaimType.STATUS}),
    EntityType.GAME: frozenset({ClaimType.IDENTITY}),
    EntityType.PERSON: frozenset({ClaimType.IDENTITY, ClaimType.BY_CONNECTION}),
    EntityType.CONTACT: frozenset({ClaimType.CONTACT_PUBLICATION}),
}

_CORE_COMPANY_TYPES = frozenset(
    {
        CompanyType.GAME_DEVELOPER,
        CompanyType.INDIE_TEAM,
        CompanyType.CO_DEVELOPMENT,
        CompanyType.GAME_ART,
        CompanyType.GAME_AUDIO,
        CompanyType.GAME_QA,
        CompanyType.GAME_TECHNOLOGY,
    }
)

_EMAIL_PATTERN = re.compile(
    r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+"
)
_PHONE_PATTERN = re.compile(r"(?:\+\d{1,3}[ \t().-]*)?(?:\d[ \t().-]*){9,}")
_BUSINESS_IDENTIFIER_PATTERN = re.compile(
    r"\b(?:KRS|UNP|УНП)\s*[:№#]?\s*\d{9,10}\b",
    flags=re.IGNORECASE,
)
_ISO_DATE_PATTERN = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_VERSION_PATTERN = re.compile(
    r"\b(?:version|versión|wersja|версия)\s+\d+(?:\.\d+){2,}\b",
    flags=re.IGNORECASE,
)
_SECRET_PATTERN = re.compile(
    r"(?:sk-[a-z0-9_-]{12,}|api[_-]?key\s*[:=]|bearer\s+[a-z0-9._-]{12,})",
    flags=re.IGNORECASE,
)
_SENSITIVE_KEYS = frozenset(
    {
        "date_of_birth",
        "government_id",
        "home_address",
        "passport_number",
        "personal_email",
        "personal_phone",
        "private_email",
    }
)


def _ratio_metric(
    name: str,
    numerator: int,
    denominator: int,
    *,
    minimum: float,
) -> QAMetric:
    value = numerator / denominator if denominator else 0.0
    return QAMetric(
        name=name,
        numerator=numerator,
        denominator=denominator,
        value=value,
        threshold=f">={minimum:.2%}",
        passed=bool(denominator) and value >= minimum,
    )


def _count_metric(
    name: str,
    count: int,
    *,
    minimum: int,
    maximum: int | None = None,
) -> QAMetric:
    passed = count >= minimum and (maximum is None or count <= maximum)
    threshold = f">={minimum}" if maximum is None else f"{minimum}..{maximum}"
    return QAMetric(
        name=name,
        numerator=count,
        denominator=1,
        value=float(count),
        threshold=threshold,
        passed=passed,
    )


def _maximum_ratio_metric(
    name: str,
    numerator: int,
    denominator: int,
    *,
    maximum: float,
) -> QAMetric:
    value = numerator / denominator if denominator else 0.0
    return QAMetric(
        name=name,
        numerator=numerator,
        denominator=denominator,
        value=value,
        threshold=f"<{maximum:.2%}",
        passed=not denominator or value < maximum,
    )


def _claim_is_publishable(claim: Claim) -> bool:
    return (
        claim.confidence is ConfidenceLevel.A and claim.status is ClaimStatus.VERIFIED
    )


def _source_domain(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.").casefold()


def _sensitive_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        found = {
            str(key).casefold()
            for key in value
            if str(key).casefold() in _SENSITIVE_KEYS
        }
        for nested in value.values():
            found.update(_sensitive_keys(nested))
        return found
    if isinstance(value, list):
        found: set[str] = set()
        for nested in value:
            found.update(_sensitive_keys(nested))
        return found
    return set()


def _privacy_codes(text: str) -> set[str]:
    codes: set[str] = set()
    if _SECRET_PATTERN.search(text):
        codes.add("secret_like_text")
    phone_scan_text = _BUSINESS_IDENTIFIER_PATTERN.sub("", text)
    phone_scan_text = _ISO_DATE_PATTERN.sub("", phone_scan_text)
    phone_scan_text = _VERSION_PATTERN.sub("", phone_scan_text)
    if _PHONE_PATTERN.search(phone_scan_text):
        codes.add("phone_like_text")
    if any(
        not is_plausible_corporate_email(match.group())
        for match in _EMAIL_PATTERN.finditer(text)
    ):
        codes.add("personal_email_like_text")
    return codes


def _required_claim_types(
    entity_type: EntityType,
    record: StrictModel,
) -> frozenset[ClaimType]:
    if entity_type is not EntityType.RELATION:
        return _KEY_CLAIMS[entity_type]

    relation = record
    if not isinstance(relation, Relation):
        raise TypeError("relation entity must use the Relation model")
    if relation.relation_type is RelationType.PERSON_COMPANY:
        return frozenset({ClaimType.EMPLOYMENT})
    if relation.relation_type in {
        RelationType.COMPANY_GAME,
        RelationType.PERSON_GAME,
    }:
        return frozenset({ClaimType.AUTHORSHIP})
    return frozenset({ClaimType.IDENTITY})


def audit_bundle(
    bundle: RegistryBundle,
    manual_reviews: tuple[ManualReview, ...] = (),
) -> QAReport:
    """Audit one validated bundle against evidence and pilot requirements."""

    issues: list[QAIssue] = []
    claims = {claim.id: claim for claim in bundle.claims}
    sources = {source.id: source for source in bundle.sources}
    companies = {company.id: company for company in bundle.companies}
    games = {game.id: game for game in bundle.games}
    people = {person.id: person for person in bundle.people}
    legal_entities = {entity.id: entity for entity in bundle.legal_entities}
    relations = {relation.id: relation for relation in bundle.relations}
    contacts = {contact.id: contact for contact in bundle.contacts}
    entity_maps: dict[EntityType, dict[str, Any]] = {
        EntityType.COMPANY: companies,
        EntityType.LEGAL_ENTITY: legal_entities,
        EntityType.GAME: games,
        EntityType.PERSON: people,
        EntityType.RELATION: relations,
        EntityType.CONTACT: contacts,
    }
    published_bundle = filter_verified(bundle)
    published_entity_maps: dict[EntityType, dict[str, Any]] = {
        EntityType.COMPANY: {
            record.id: record for record in published_bundle.companies
        },
        EntityType.LEGAL_ENTITY: {
            record.id: record for record in published_bundle.legal_entities
        },
        EntityType.GAME: {record.id: record for record in published_bundle.games},
        EntityType.PERSON: {record.id: record for record in published_bundle.people},
        EntityType.RELATION: {
            record.id: record for record in published_bundle.relations
        },
        EntityType.CONTACT: {record.id: record for record in published_bundle.contacts},
    }
    privacy_subjects: set[tuple[str, str]] = set()

    def add(
        code: str,
        dataset: str,
        record_id: str | None,
        message: str,
        *,
        severity: Severity = Severity.ERROR,
    ) -> None:
        issues.append(QAIssue(code, severity, dataset, record_id, message))

    for claim in bundle.claims:
        if claim.subject_id not in entity_maps[claim.subject_type]:
            add(
                "claim_subject_missing",
                "claims",
                claim.id,
                f"missing {claim.subject_type.value} {claim.subject_id}",
            )

        sensitive_keys = _sensitive_keys(claim.asserted_value)
        if sensitive_keys:
            privacy_subjects.add(("claims", claim.id))
            add(
                "sensitive_claim_key",
                "claims",
                claim.id,
                "forbidden sensitive keys: " + ", ".join(sorted(sensitive_keys)),
            )
        privacy_text = "\n".join(
            [claim.statement, *(item.excerpt for item in claim.evidence)]
        )
        for code in sorted(_privacy_codes(privacy_text)):
            privacy_subjects.add(("claims", claim.id))
            add(
                code,
                "claims",
                claim.id,
                "claim or evidence contains disallowed personal/secret-like text",
            )

        evidence_ids = {evidence.source_id for evidence in claim.evidence}
        evidence_domains = {_source_domain(evidence.url) for evidence in claim.evidence}
        primary_count = sum(
            evidence.reliability is SourceReliability.PRIMARY
            for evidence in claim.evidence
        )
        secondary_count = sum(
            evidence.reliability is SourceReliability.RELIABLE_SECONDARY
            for evidence in claim.evidence
        )

        for evidence in claim.evidence:
            source = sources.get(evidence.source_id)
            if source is None:
                add(
                    "evidence_source_missing",
                    "claims",
                    claim.id,
                    f"missing source {evidence.source_id}",
                )
                continue
            if source.url != evidence.url:
                add(
                    "evidence_url_mismatch",
                    "claims",
                    claim.id,
                    f"source {source.id} URL differs from evidence snapshot",
                )
            if len(evidence.excerpt.split()) > 25:
                add(
                    "evidence_excerpt_too_long",
                    "claims",
                    claim.id,
                    "supporting excerpt exceeds 25 words",
                    severity=Severity.WARNING,
                )

        if claim.confidence is ConfidenceLevel.A:
            if not _claim_is_publishable(claim):
                add(
                    "level_a_not_verified",
                    "claims",
                    claim.id,
                    "level A claim must have verified status",
                )
            if len(evidence_ids) < 2 or primary_count < 1 or secondary_count < 1:
                add(
                    "level_a_source_mix",
                    "claims",
                    claim.id,
                    "level A requires unique primary and reliable secondary sources",
                )
            if len(evidence_domains) < 2:
                add(
                    "level_a_source_independence",
                    "claims",
                    claim.id,
                    "level A evidence must come from at least two domains",
                )
        elif claim.confidence is ConfidenceLevel.B and secondary_count < 2:
            add(
                "level_b_source_mix",
                "claims",
                claim.id,
                "level B requires two reliable secondary sources",
            )

    for entity_type, records in entity_maps.items():
        for record in records.values():
            for claim_id in record.claim_ids:
                claim = claims.get(claim_id)
                if claim is None:
                    add(
                        "entity_claim_missing",
                        f"{entity_type.value}s",
                        record.id,
                        f"missing claim {claim_id}",
                    )
                elif (
                    claim.subject_type is not entity_type
                    or claim.subject_id != record.id
                ):
                    add(
                        "entity_claim_subject_mismatch",
                        f"{entity_type.value}s",
                        record.id,
                        f"claim {claim_id} belongs to another subject",
                    )

    for entity in bundle.legal_entities:
        if entity.company_id not in companies:
            add(
                "legal_entity_company_missing",
                "legal_entities",
                entity.id,
                f"missing company {entity.company_id}",
            )

    for relation in bundle.relations:
        endpoints = (
            ("company", relation.company_id, companies),
            ("related company", relation.related_company_id, companies),
            ("game", relation.game_id, games),
            ("person", relation.person_id, people),
        )
        for label, identifier, records in endpoints:
            if identifier is not None and identifier not in records:
                add(
                    "relation_endpoint_missing",
                    "relations",
                    relation.id,
                    f"missing {label} {identifier}",
                )

    for contact in bundle.contacts:
        if contact.company_id is not None and contact.company_id not in companies:
            add(
                "contact_company_missing",
                "contacts",
                contact.id,
                f"missing company {contact.company_id}",
            )
        if contact.person_id is not None and contact.person_id not in people:
            add(
                "contact_person_missing",
                "contacts",
                contact.id,
                f"missing person {contact.person_id}",
            )
        if contact.source_id not in sources:
            add(
                "contact_source_missing",
                "contacts",
                contact.id,
                f"missing source {contact.source_id}",
            )
        if not is_allowed_contact_type(contact.channel_type.value):
            add(
                "contact_type_forbidden",
                "contacts",
                contact.id,
                f"forbidden contact type {contact.channel_type.value}",
            )
        if contact.channel_type.value in {
            "corporate_email",
            "work_email",
        } and not is_plausible_corporate_email(contact.value):
            add(
                "corporate_email_not_corporate",
                "contacts",
                contact.id,
                "corporate email uses a personal provider or is malformed",
            )

    review_claim_ids: set[str] = set()
    valid_manual_reviews: list[ManualReview] = []
    for review in manual_reviews:
        if review.claim_id in review_claim_ids:
            add(
                "duplicate_manual_review",
                "manual_reviews",
                review.id,
                f"claim {review.claim_id} appears more than once",
            )
            continue
        review_claim_ids.add(review.claim_id)
        claim = claims.get(review.claim_id)
        if claim is None:
            add(
                "manual_review_claim_missing",
                "manual_reviews",
                review.id,
                f"missing claim {review.claim_id}",
            )
            continue
        if not _claim_is_publishable(claim):
            add(
                "manual_review_not_level_a",
                "manual_reviews",
                review.id,
                "manual precision sample must reference a published level-A claim",
            )
            continue
        if claim.subject_id not in published_entity_maps[claim.subject_type]:
            add(
                "manual_review_subject_not_published",
                "manual_reviews",
                review.id,
                "manual precision sample must reference a published subject",
            )
            continue
        if review.reviewed_at < claim.created_at:
            add(
                "manual_review_predates_claim",
                "manual_reviews",
                review.id,
                "manual review cannot predate the claim",
            )
            continue
        if claim.reviewed_by and (
            review.reviewer.casefold() == claim.reviewed_by.casefold()
        ):
            add(
                "manual_review_not_independent",
                "manual_reviews",
                review.id,
                "sample reviewer must differ from the initial reviewer",
            )
            continue
        valid_manual_reviews.append(review)
        if not review.correct:
            add(
                "manual_review_false_positive",
                "claims",
                claim.id,
                "a sampled level-A claim was judged incorrect",
            )

    for person in bundle.people:
        if (
            person.confidence is ConfidenceLevel.A
            and person.by_connection is PersonConnectionLevel.CANDIDATE
        ):
            add(
                "candidate_person_published",
                "people",
                person.id,
                "candidate connection cannot be level A",
            )

    grouped_claims: dict[tuple[EntityType, str, str], list[Claim]] = {}
    for claim in bundle.claims:
        key = (claim.subject_type, claim.subject_id, claim.predicate)
        grouped_claims.setdefault(key, []).append(claim)

    contradictions = 0
    contradictions_rereviewed = 0
    for group in grouped_claims.values():
        relevant_claims = [
            claim
            for claim in group
            if claim.status in {ClaimStatus.VERIFIED, ClaimStatus.CONFLICTED}
        ]
        values = {repr(claim.asserted_value) for claim in relevant_claims}
        if len(values) < 2:
            continue
        contradictions += 1
        if all(claim.independent_reviewed_by for claim in relevant_claims):
            contradictions_rereviewed += 1
        else:
            for claim in relevant_claims:
                add(
                    "contradiction_not_rereviewed",
                    "claims",
                    claim.id,
                    "conflicting values require independent re-review",
                )

    published_companies = published_bundle.companies
    published_games = published_bundle.games
    published_people = published_bundle.people

    duplicate_labels = [
        *[
            EntityLabel(company.id, company.name, tuple(company.aliases))
            for company in published_companies
        ],
        *[
            EntityLabel(game.id, game.title, tuple(game.aliases))
            for game in published_games
        ],
        *[
            EntityLabel(person.id, person.display_name, tuple(person.name_variants))
            for person in published_people
        ],
    ]
    duplicate_suggestions = find_merge_suggestions(duplicate_labels)
    duplicate_ids = {
        entity_id
        for suggestion in duplicate_suggestions
        for entity_id in suggestion.entity_ids
    }
    for suggestion in duplicate_suggestions:
        add(
            "possible_duplicate",
            "entity_resolution",
            None,
            f"shared normalized label {suggestion.normalized_label!r}: "
            + ", ".join(suggestion.entity_ids),
            severity=Severity.WARNING,
        )
    published_records = [
        (entity_type, record)
        for entity_type, records in published_entity_maps.items()
        for record in records.values()
    ]

    by_subjects = {
        (claim.subject_type, claim.subject_id)
        for claim in bundle.claims
        if claim.claim_type is ClaimType.BY_CONNECTION and _claim_is_publishable(claim)
    }
    by_required = [
        (EntityType.COMPANY, company.id) for company in published_companies
    ] + [(EntityType.PERSON, person.id) for person in published_people]

    key_units = 0
    backed_key_units = 0
    for entity_type, record in published_records:
        required = _required_claim_types(entity_type, record)
        record_claims = [
            claims[claim_id] for claim_id in record.claim_ids if claim_id in claims
        ]
        for claim_type in required:
            key_units += 1
            if any(
                claim.claim_type is claim_type and _claim_is_publishable(claim)
                for claim in record_claims
            ):
                backed_key_units += 1

    rereviewed_subjects = {
        (claim.subject_type, claim.subject_id)
        for claim in bundle.claims
        if _claim_is_publishable(claim) and claim.independent_reviewed_by
    }
    published_subjects = {
        (entity_type, record.id)
        for entity_type, records in published_entity_maps.items()
        for record in records.values()
    }

    priority_companies = [
        company
        for company in published_companies
        if company.company_type in _CORE_COMPANY_TYPES
    ]
    contacted_company_ids = {
        contact.company_id
        for contact in published_bundle.contacts
        if contact.company_id is not None and contact.source_id in sources
    }

    metrics = [
        _count_metric(
            "level_a_companies",
            len(published_companies),
            minimum=40,
            maximum=50,
        ),
        _count_metric("level_a_games", len(published_games), minimum=75),
        _count_metric("level_a_people", len(published_people), minimum=75),
        _ratio_metric(
            "belarus_claim_coverage",
            sum(subject in by_subjects for subject in by_required),
            len(by_required),
            minimum=1.0,
        ),
        _ratio_metric(
            "key_field_evidence_coverage",
            backed_key_units,
            key_units,
            minimum=0.9,
        ),
        _ratio_metric(
            "priority_company_contact_coverage",
            sum(company.id in contacted_company_ids for company in priority_companies),
            len(priority_companies),
            minimum=0.6,
        ),
        _ratio_metric(
            "independent_rereview_coverage",
            len(rereviewed_subjects & published_subjects),
            len(published_subjects),
            minimum=0.1,
        ),
        _ratio_metric(
            "manual_level_a_sample_precision",
            sum(review.correct for review in valid_manual_reviews),
            len(valid_manual_reviews),
            minimum=0.95,
        ),
        _maximum_ratio_metric(
            "possible_duplicate_rate",
            len(duplicate_ids),
            len(duplicate_labels),
            maximum=0.03,
        ),
        QAMetric(
            name="privacy_policy_compliance",
            numerator=(len(bundle.claims) - len(privacy_subjects)),
            denominator=len(bundle.claims),
            value=(
                (len(bundle.claims) - len(privacy_subjects)) / len(bundle.claims)
                if bundle.claims
                else 1.0
            ),
            threshold="100%",
            passed=not privacy_subjects,
        ),
        QAMetric(
            name="contradiction_rereview_coverage",
            numerator=contradictions_rereviewed,
            denominator=contradictions,
            value=(
                contradictions_rereviewed / contradictions if contradictions else 1.0
            ),
            threshold="100% when contradictions exist",
            passed=not contradictions or contradictions_rereviewed == contradictions,
        ),
    ]

    issues.sort(
        key=lambda issue: (
            issue.severity.value,
            issue.code,
            issue.record_id or "",
        )
    )
    return QAReport(tuple(issues), tuple(metrics))


__all__ = [
    "ManualReview",
    "QAIssue",
    "QAMetric",
    "QAReport",
    "Severity",
    "audit_bundle",
]
