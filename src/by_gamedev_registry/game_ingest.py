"""Conservative ingestion for game identity and company-role evidence batches."""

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
    RegistryBundle,
    Relation,
    RelationType,
    Source,
    SourceReliability,
    StrictModel,
)
from .normalization import normalize_url, stable_id


class RawGameEvidence(StrictModel):
    exact_url: str
    title: str
    source_type: str
    reliability: Literal["primary", "reliable_secondary", "supplementary"]
    publication_date: date | datetime | None = None
    accessed_at: date | datetime
    excerpt: str

    @field_validator("excerpt")
    @classmethod
    def validate_excerpt_length(cls, value: str) -> str:
        if len(value.split()) > 25:
            raise ValueError("evidence excerpt must not exceed 25 words")
        return value


class RawGameClaim(StrictModel):
    claim_id: str
    predicate: Literal["game_identity", "company_game_role"]
    company: str | None
    statement: str
    confidence: Literal["A", "B", "C"]
    evidence: list[RawGameEvidence] = Field(min_length=1)


class RawGameCompanyRelation(StrictModel):
    company: str
    role: str


class RawGameCandidate(StrictModel):
    title: str
    aliases: list[str] = Field(default_factory=list)
    platforms: list[str] = Field(default_factory=list)
    release_status: Literal[
        "announced",
        "early_access",
        "released",
        "cancelled",
        "unknown",
    ]
    release_at: date | datetime | None = None
    official_url: str | None = None
    store_ids: dict[str, str] = Field(default_factory=dict)
    company_relations: list[RawGameCompanyRelation] = Field(default_factory=list)
    claims: list[RawGameClaim] = Field(min_length=1)


class RawGameBatch(StrictModel):
    batch_id: str
    accessed_at: date | datetime
    games: list[RawGameCandidate] = Field(min_length=1)


_GAME_BATCH_ADAPTER = TypeAdapter(RawGameBatch)


@dataclass(frozen=True, slots=True)
class GameIngestReport:
    games: int
    relations: int
    game_claims: int
    relation_claims: int
    sources: int
    reviewable_level_a_claims: int
    source_mix_blocked_claims: int
    games_missing_identity_claim: int
    relations_missing_role_claim: int
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, JsonValue]:
        return asdict(self)


def load_game_batch(path: Path) -> RawGameBatch:
    """Load and strictly validate one raw game evidence batch."""

    return _GAME_BATCH_ADAPTER.validate_json(path.read_text(encoding="utf-8"))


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


def game_batch_to_bundle(
    batch: RawGameBatch,
    existing: RegistryBundle | None = None,
) -> tuple[RegistryBundle, GameIngestReport]:
    """Convert game evidence to C/pending records without auto-promotion."""

    existing_bundle = existing or RegistryBundle()
    known_company_ids = {company.id for company in existing_bundle.companies}
    existing_sources = {
        normalize_url(source.url): source for source in existing_bundle.sources
    }
    used_sources: dict[str, Source] = {}
    games: list[Game] = []
    relations: list[Relation] = []
    claims: list[Claim] = []
    warnings: list[str] = []
    reviewable_level_a_claims = 0
    source_mix_blocked_claims = 0
    games_missing_identity_claim = 0
    relations_missing_role_claim = 0
    game_claim_count = 0
    relation_claim_count = 0

    def source_for(raw: RawGameEvidence) -> Source:
        url = normalize_url(raw.exact_url)
        source_type, reliability, _ = classify_raw_source(
            raw.source_type,
            raw.reliability,
        )
        source = used_sources.get(url) or existing_sources.get(url)
        should_upgrade = (
            source is not None
            and source.reliability is SourceReliability.SUPPLEMENTARY
            and reliability is not SourceReliability.SUPPLEMENTARY
        )
        if source is None or should_upgrade:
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

    for raw_game in batch.games:
        game_id = stable_id("game", raw_game.title)
        company_roles = {
            relation.company: relation.role for relation in raw_game.company_relations
        }
        game_claim_ids: list[str] = []
        relation_claims: dict[str, list[str]] = {}
        identity_claims = [
            claim for claim in raw_game.claims if claim.predicate == "game_identity"
        ]
        if not identity_claims:
            games_missing_identity_claim += 1

        for raw_claim in raw_game.claims:
            evidence_items: list[Evidence] = []
            for raw_evidence in raw_claim.evidence:
                source = source_for(raw_evidence)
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
            if raw_claim.confidence == ConfidenceLevel.A.value:
                if _has_level_a_mix(evidence_items):
                    reviewable_level_a_claims += 1
                else:
                    source_mix_blocked_claims += 1
            created_at = max(item.accessed_at for item in evidence_items)
            if raw_claim.predicate == "game_identity":
                subject_type = EntityType.GAME
                subject_id = game_id
                claim_type = ClaimType.IDENTITY
                game_claim_ids.append(raw_claim.claim_id)
                game_claim_count += 1
            else:
                if raw_claim.company is None:
                    warnings.append(
                        f"{raw_game.title}: role claim {raw_claim.claim_id} "
                        "has no company"
                    )
                    continue
                company_id = stable_id("company", raw_claim.company)
                relation_role = company_roles.get(
                    raw_claim.company,
                    "unspecified role",
                )
                relation_id = stable_id(
                    "relation",
                    f"{company_id}|{game_id}|{relation_role}",
                )
                subject_type = EntityType.RELATION
                subject_id = relation_id
                claim_type = ClaimType.AUTHORSHIP
                relation_claims.setdefault(company_id, []).append(raw_claim.claim_id)
                relation_claim_count += 1
            claims.append(
                Claim(
                    id=raw_claim.claim_id,
                    subject_type=subject_type,
                    subject_id=subject_id,
                    claim_type=claim_type,
                    predicate=raw_claim.predicate,
                    asserted_value={
                        "company": raw_claim.company,
                        "raw_confidence": raw_claim.confidence,
                    },
                    statement=raw_claim.statement,
                    confidence=ConfidenceLevel.C,
                    status=ClaimStatus.PENDING,
                    evidence=evidence_items,
                    created_at=created_at,
                )
            )

        games.append(
            Game(
                id=game_id,
                title=raw_game.title,
                aliases=raw_game.aliases,
                platforms=raw_game.platforms,
                release_at=(
                    raw_datetime_to_utc(raw_game.release_at)
                    if raw_game.release_at is not None
                    else None
                ),
                release_status=GameReleaseStatus(raw_game.release_status),
                store_ids=raw_game.store_ids,
                official_url=(
                    normalize_url(raw_game.official_url)
                    if raw_game.official_url
                    else None
                ),
                confidence=ConfidenceLevel.C,
                claim_ids=game_claim_ids,
            )
        )

        for raw_relation in raw_game.company_relations:
            company_id = stable_id("company", raw_relation.company)
            if existing is not None and company_id not in known_company_ids:
                warnings.append(
                    f"{raw_game.title}: missing company {raw_relation.company}"
                )
                continue
            relation_id = stable_id(
                "relation",
                f"{company_id}|{game_id}|{raw_relation.role}",
            )
            claim_ids = relation_claims.get(company_id, [])
            if not claim_ids:
                relations_missing_role_claim += 1
            relations.append(
                Relation(
                    id=relation_id,
                    relation_type=RelationType.COMPANY_GAME,
                    company_id=company_id,
                    game_id=game_id,
                    role=raw_relation.role,
                    confidence=ConfidenceLevel.C,
                    claim_ids=claim_ids,
                )
            )

    result = RegistryBundle(
        games=sorted(games, key=lambda item: item.id),
        relations=sorted(relations, key=lambda item: item.id),
        claims=sorted(claims, key=lambda item: item.id),
        sources=sorted(used_sources.values(), key=lambda item: item.id),
    )
    report = GameIngestReport(
        games=len(result.games),
        relations=len(result.relations),
        game_claims=game_claim_count,
        relation_claims=relation_claim_count,
        sources=len(result.sources),
        reviewable_level_a_claims=reviewable_level_a_claims,
        source_mix_blocked_claims=source_mix_blocked_claims,
        games_missing_identity_claim=games_missing_identity_claim,
        relations_missing_role_claim=relations_missing_role_claim,
        warnings=tuple(warnings),
    )
    return result, report


__all__ = [
    "GameIngestReport",
    "RawGameBatch",
    "RawGameCandidate",
    "load_game_batch",
    "game_batch_to_bundle",
]
