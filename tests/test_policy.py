from by_gamedev_registry.policy import (
    has_level_a_source_mix,
    is_allowed_contact_type,
    is_plausible_corporate_email,
    is_public_http_url,
)


def test_contact_policy_is_allowlist_based() -> None:
    assert is_allowed_contact_type("contact_form")
    assert not is_allowed_contact_type("personal_phone")
    assert not is_allowed_contact_type("new_unknown_type")


def test_personal_email_provider_is_rejected() -> None:
    assert is_plausible_corporate_email("biz@example-studio.com")
    assert not is_plausible_corporate_email("person@gmail.com")


def test_only_public_http_urls_are_allowed() -> None:
    assert is_public_http_url("https://example.com/contact")
    assert not is_public_http_url("ftp://example.com/file")


def test_level_a_requires_primary_and_independent_sources() -> None:
    assert has_level_a_source_mix(["official_website", "industry_media"])
    assert not has_level_a_source_mix(["official_website", "official_store"])
