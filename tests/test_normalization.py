from by_gamedev_registry.normalization import (
    EntityLabel,
    find_merge_suggestions,
    normalize_label,
    normalize_url,
    stable_id,
)


def test_normalize_label_preserves_semantics() -> None:
    assert normalize_label("  Wargaming\u00a0 Minsk  ") == "wargaming minsk"


def test_stable_id_is_deterministic() -> None:
    assert stable_id("company", "Foo") == stable_id("company", " foo ")


def test_normalize_url_removes_fragment_and_default_port() -> None:
    assert (
        normalize_url("HTTPS://Example.COM:443/about/#team")
        == "https://example.com/about"
    )


def test_merge_suggestions_require_exact_normalized_alias() -> None:
    entities = [
        EntityLabel("company_a", "Foo Studio", ("Foo",)),
        EntityLabel("company_b", "FOO", ()),
        EntityLabel("company_c", "Different", ()),
    ]

    suggestions = find_merge_suggestions(entities)

    assert suggestions[0].normalized_label == "foo"
    assert suggestions[0].entity_ids == ("company_a", "company_b")
