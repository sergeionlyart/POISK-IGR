"""Deterministic normalization and conservative entity-resolution helpers."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import SplitResult, urlsplit, urlunsplit

_WHITESPACE_RE = re.compile(r"\s+")
_ID_PREFIX_RE = re.compile(r"^[a-z][a-z0-9_]{1,15}$")


def normalize_label(value: str) -> str:
    """Normalize a label for comparison without guessing transliterations."""

    normalized = unicodedata.normalize("NFKC", value).casefold().strip()
    return _WHITESPACE_RE.sub(" ", normalized)


def normalize_url(value: str) -> str:
    """Normalize safe URL components while preserving path and query meaning."""

    parsed = urlsplit(value.strip())
    scheme = parsed.scheme.casefold()
    hostname = (parsed.hostname or "").casefold()
    port = parsed.port
    if port is not None and not (
        (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    ):
        hostname = f"{hostname}:{port}"

    path = parsed.path or "/"
    if path != "/":
        path = path.rstrip("/")

    normalized = SplitResult(
        scheme=scheme,
        netloc=hostname,
        path=path,
        query=parsed.query,
        fragment="",
    )
    return urlunsplit(normalized)


def stable_id(prefix: str, canonical_name: str) -> str:
    """Build a reproducible opaque ID from an explicitly chosen canonical name."""

    if not _ID_PREFIX_RE.fullmatch(prefix):
        raise ValueError("prefix must be a lowercase identifier")
    label = normalize_label(canonical_name)
    if not label:
        raise ValueError("canonical_name must not be empty")
    digest = hashlib.blake2s(label.encode("utf-8"), digest_size=8).hexdigest()
    return f"{prefix}_{digest}"


@dataclass(frozen=True, slots=True)
class EntityLabel:
    """Canonical label and user-confirmed aliases for one entity."""

    entity_id: str
    canonical_name: str
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class MergeSuggestion:
    """A non-binding exact-alias collision requiring human review."""

    normalized_label: str
    entity_ids: tuple[str, ...]


def find_merge_suggestions(
    entities: list[EntityLabel],
) -> list[MergeSuggestion]:
    """Find exact normalized alias collisions; never auto-merge records."""

    index: dict[str, set[str]] = defaultdict(set)
    for entity in entities:
        for label in (entity.canonical_name, *entity.aliases):
            normalized = normalize_label(label)
            if normalized:
                index[normalized].add(entity.entity_id)

    return [
        MergeSuggestion(normalized_label=label, entity_ids=tuple(sorted(ids)))
        for label, ids in sorted(index.items())
        if len(ids) > 1
    ]
