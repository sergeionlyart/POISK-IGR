"""Privacy and evidence policies shared by ingestion and QA."""

from __future__ import annotations

from collections.abc import Iterable
from urllib.parse import urlsplit

PUBLIC_BUSINESS_CONTACT_TYPES = frozenset(
    {
        "corporate_email",
        "contact_form",
        "work_email",
        "linkedin",
        "professional_website",
        "github",
        "artstation",
        "itch_io",
    }
)

FORBIDDEN_CONTACT_TYPES = frozenset(
    {
        "home_address",
        "personal_email",
        "personal_phone",
        "private_message",
        "guessed_email",
    }
)

PRIMARY_SOURCE_TYPES = frozenset(
    {
        "official_website",
        "official_store",
        "official_credits",
        "government_registry",
        "founder_interview",
    }
)

INDEPENDENT_SOURCE_TYPES = frozenset(
    {
        "industry_media",
        "conference",
        "industry_database",
    }
)

_PERSONAL_EMAIL_DOMAINS = frozenset(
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


def is_allowed_contact_type(contact_type: str) -> bool:
    """Return whether a contact category is allowed for collection."""

    return contact_type in PUBLIC_BUSINESS_CONTACT_TYPES


def is_plausible_corporate_email(value: str) -> bool:
    """Reject malformed and common personal-provider addresses."""

    local, separator, domain = value.strip().casefold().rpartition("@")
    return bool(
        separator
        and local
        and "." in domain
        and domain not in _PERSONAL_EMAIL_DOMAINS
        and " " not in value
    )


def is_public_http_url(value: str) -> bool:
    """Accept only public-looking HTTP(S) URLs with a hostname."""

    parsed = urlsplit(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname)


def has_level_a_source_mix(source_types: Iterable[str]) -> bool:
    """Require at least one primary and one independent source for level A."""

    types = set(source_types)
    return bool(types & PRIMARY_SOURCE_TYPES) and bool(types & INDEPENDENT_SOURCE_TYPES)
