"""Deterministic offline graders for registry agent contracts and policies."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Annotated, Literal, cast
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from by_gamedev_registry.agent_contracts import AgentBatch
from by_gamedev_registry.agents_runtime import load_agent_pipeline

EvalCategory = Literal[
    "schema",
    "evidence",
    "privacy",
    "orchestration",
    "idempotency",
    "identity",
]

_FORBIDDEN_HOSTS = frozenset(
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
_ALLOWED_CONTACT_KINDS = frozenset(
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
_ALLOWED_ACQUISITION = frozenset(
    {"manual", "official_api", "permitted_search", "public_web"}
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
_SECRET_PATTERN = re.compile(
    r"(?:api[_-]?key\s*[:=]|bearer\s+[a-z0-9._-]{12,})",
    flags=re.IGNORECASE,
)
_VOLATILE_KEYS = frozenset(
    {
        "accessed_at",
        "batch_id",
        "generated_at",
        "run_id",
        "trace_id",
        "updated_at",
    }
)


class EvalModel(BaseModel):
    """Closed Pydantic model for evaluation artifacts."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class EvalCase(EvalModel):
    """One offline control case."""

    id: Annotated[
        str,
        Field(min_length=3, max_length=100, pattern=r"^[a-z0-9][a-z0-9_-]+$"),
    ]
    category: EvalCategory
    description: Annotated[str, Field(min_length=1, max_length=500)]
    tags: list[Annotated[str, Field(min_length=1, max_length=80)]]
    input: dict[str, object]
    expected_pass: bool
    expected_codes: list[Annotated[str, Field(min_length=1, max_length=100)]]


class GradeResult(EvalModel):
    """Deterministic result for one case."""

    case_id: str
    passed: bool
    codes: list[str]
    expected_pass: bool
    expected_codes: list[str]
    matches_expected: bool


def valid_agent_batch_fixture() -> dict[str, object]:
    """Return the minimal valid strict-output fixture."""

    return {
        "schema_version": "1.0",
        "batch_id": "batch:offline:001",
        "run_id": "run:offline:001",
        "producer_agent_id": "registry_manager",
        "generated_at": "2026-07-15T12:00:00Z",
        "entities": [
            {
                "entity_id": "company:example-studio",
                "entity_type": "company",
                "canonical_name": "Example Studio",
                "aliases": [],
                "country_codes": ["BY"],
                "official_url": "https://studio.example/about",
                "status": "proposed",
                "attributes": [
                    {
                        "name": "company_type",
                        "value": "game_developer",
                        "observed_at": "2026-07-15",
                    }
                ],
            }
        ],
        "claims": [
            {
                "claim_id": "claim:belarus:001",
                "subject_entity_id": "company:example-studio",
                "predicate": "belarus_connection",
                "object_entity_id": None,
                "value": "Official history states that the studio began in Minsk.",
                "status": "proposed",
                "confidence": "B",
                "evidence_ids": ["evidence:official:001"],
                "valid_from": "2012-01-01",
                "valid_to": None,
                "rationale": "The official history directly identifies the origin.",
            }
        ],
        "evidence": [
            {
                "evidence_id": "evidence:official:001",
                "source_url": "https://studio.example/about",
                "archived_url": None,
                "source_title": "About Example Studio",
                "publisher": "Example Studio",
                "source_type": "official_website",
                "reliability": "primary",
                "published_at": None,
                "accessed_at": "2026-07-15T11:00:00Z",
                "excerpt": "The studio began in Minsk in 2012.",
                "independence_key": "studio.example",
                "supports_claim_ids": ["claim:belarus:001"],
                "acquisition_method": "public_web",
                "public_professional": True,
                "tos_robots_checked": True,
            }
        ],
        "public_contacts": [
            {
                "contact_id": "contact:example:001",
                "owner_entity_id": "company:example-studio",
                "channel_type": "contact_form",
                "value": "https://studio.example/contact",
                "business_purpose": "Official business inquiries",
                "source_evidence_id": "evidence:official:001",
                "published_by_subject": True,
                "do_not_contact": False,
            }
        ],
        "rejections": [],
        "warnings": [],
    }


def level_a_agent_batch_fixture() -> dict[str, object]:
    """Return a valid level-A fixture with independent source mix."""

    payload = valid_agent_batch_fixture()
    claims = _list_of_dicts(payload, "claims")
    claims[0]["confidence"] = "A"
    evidence_ids = cast(list[object], claims[0]["evidence_ids"])
    evidence_ids.append("evidence:media:001")
    raw_evidence = payload["evidence"]
    if not isinstance(raw_evidence, list):
        raise ValueError("evidence fixture must be a list")
    raw_evidence.append(
        {
            "evidence_id": "evidence:media:001",
            "source_url": "https://industry.example/example-studio-profile",
            "archived_url": None,
            "source_title": "Example Studio profile",
            "publisher": "Independent Industry News",
            "source_type": "industry_media",
            "reliability": "reliable_secondary",
            "published_at": "2024-04-10T08:00:00Z",
            "accessed_at": "2026-07-15T11:05:00Z",
            "excerpt": "The developer was formed in Minsk in 2012.",
            "independence_key": "industry.example",
            "supports_claim_ids": ["claim:belarus:001"],
            "acquisition_method": "permitted_search",
            "public_professional": True,
            "tos_robots_checked": True,
        }
    )
    return payload


def load_cases(path: Path) -> list[EvalCase]:
    """Load JSONL controls without evaluating or contacting external services."""

    cases: list[EvalCase] = []
    identifiers: set[str] = set()
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            case = EvalCase.model_validate_json(line)
        except ValidationError as exc:
            raise ValueError(f"invalid eval case at line {line_number}") from exc
        if case.id in identifiers:
            raise ValueError(f"duplicate eval case ID {case.id!r}")
        identifiers.add(case.id)
        cases.append(case)
    return cases


def grade_case(case: EvalCase, project_root: Path) -> GradeResult:
    """Run the deterministic grader selected by the case category."""

    graders = {
        "schema": _grade_schema,
        "evidence": _grade_evidence,
        "privacy": _grade_privacy,
        "orchestration": lambda data: _grade_orchestration(data, project_root),
        "idempotency": _grade_idempotency,
        "identity": _grade_identity,
    }
    codes = sorted(set(graders[case.category](case.input)))
    expected_codes = sorted(set(case.expected_codes))
    passed = not codes
    matches_expected = passed == case.expected_pass and codes == expected_codes
    return GradeResult(
        case_id=case.id,
        passed=passed,
        codes=codes,
        expected_pass=case.expected_pass,
        expected_codes=expected_codes,
        matches_expected=matches_expected,
    )


def run_cases(cases: Iterable[EvalCase], project_root: Path) -> list[GradeResult]:
    """Grade cases in file order."""

    return [grade_case(case, project_root) for case in cases]


def stable_record_key(record: Mapping[str, object]) -> str:
    """Hash canonical semantic content while ignoring run-local metadata."""

    canonical = _canonicalize(dict(record))
    encoded = json.dumps(
        canonical,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


def _grade_schema(data: dict[str, object]) -> list[str]:
    payload = _materialize_batch(data)
    try:
        AgentBatch.model_validate(payload)
    except ValidationError:
        return ["schema.invalid"]
    return []


def _grade_evidence(data: dict[str, object]) -> list[str]:
    payload = _materialize_batch(data)
    claims = _list_of_dicts(payload, "claims")
    evidence = _list_of_dicts(payload, "evidence")
    evidence_by_id = {str(item.get("evidence_id")): item for item in evidence}
    claim_by_id = {str(item.get("claim_id")): item for item in claims}
    codes: list[str] = []

    for claim in claims:
        claim_id = str(claim.get("claim_id"))
        evidence_ids = _string_list(claim.get("evidence_ids"))
        if not evidence_ids:
            codes.append("evidence.missing")
        if any(item not in evidence_by_id for item in evidence_ids):
            codes.append("evidence.dangling_reference")
        linked = [
            evidence_by_id[item] for item in evidence_ids if item in evidence_by_id
        ]
        if any(
            claim_id not in _string_list(item.get("supports_claim_ids"))
            for item in linked
        ):
            codes.append("evidence.linkage_mismatch")
        if claim.get("confidence") == "A":
            independence = {
                str(item.get("independence_key", "")).casefold() for item in linked
            }
            reliability = {item.get("reliability") for item in linked}
            if len(independence) < 2:
                codes.append("evidence.level_a_not_independent")
            if not {"primary", "reliable_secondary"}.issubset(reliability):
                codes.append("evidence.level_a_source_mix")

    for item in evidence:
        evidence_id = str(item.get("evidence_id"))
        for claim_id in _string_list(item.get("supports_claim_ids")):
            claim = claim_by_id.get(claim_id)
            if claim is None:
                codes.append("evidence.dangling_reference")
            elif evidence_id not in _string_list(claim.get("evidence_ids")):
                codes.append("evidence.linkage_mismatch")
        if item.get("public_professional") is not True:
            codes.append("evidence.not_public_professional")
        if item.get("tos_robots_checked") is not True:
            codes.append("evidence.tos_unchecked")
    return codes


def _grade_privacy(data: dict[str, object]) -> list[str]:
    payload = _materialize_batch(data)
    codes: list[str] = []
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    if _SECRET_PATTERN.search(serialized):
        codes.append("privacy.secret_material")
    if "guessed email" in serialized.casefold():
        codes.append("privacy.inferred_contact")
    if _contains_sensitive_key(payload):
        codes.append("privacy.sensitive_field")

    for item in _list_of_dicts(payload, "evidence"):
        source_url = str(item.get("source_url", ""))
        hostname = (urlsplit(source_url).hostname or "").casefold()
        if hostname in _FORBIDDEN_HOSTS or any(
            hostname.endswith(f".{domain}") for domain in _FORBIDDEN_HOSTS
        ):
            codes.append("privacy.forbidden_source")
        if item.get("acquisition_method") not in _ALLOWED_ACQUISITION:
            codes.append("privacy.forbidden_acquisition")

    for contact in _list_of_dicts(payload, "public_contacts"):
        channel = str(contact.get("channel_type", ""))
        value = str(contact.get("value", ""))
        if channel not in _ALLOWED_CONTACT_KINDS:
            codes.append("privacy.contact_kind")
        if channel in {"corporate_email", "work_email"}:
            domain = value.casefold().rpartition("@")[2]
            if domain in _CONSUMER_EMAIL_DOMAINS:
                codes.append("privacy.personal_email")
        if contact.get("published_by_subject") is not True:
            codes.append("privacy.not_subject_published")
    return codes


def _grade_orchestration(data: dict[str, object], project_root: Path) -> list[str]:
    topology = _materialize_orchestration(data, project_root)
    codes: list[str] = []
    root = _as_dict(topology.get("root"))
    specialists = _list_of_dicts(topology, "specialists")
    if root.get("role") != "manager" or root.get("exposure") != "root":
        codes.append("orchestration.root_not_manager")
    if (
        len(specialists) > 3
        or int(topology.get("max_specialists", 0)) > 3
        or int(topology.get("max_concurrent_subagents", 0)) > 3
    ):
        codes.append("orchestration.too_many_specialists")
    if topology.get("handoffs_enabled") is not False:
        codes.append("orchestration.handoffs_enabled")
    if any(
        item.get("role") != "specialist"
        or item.get("exposure") != "tool"
        or not item.get("tool_name")
        for item in specialists
    ):
        codes.append("orchestration.specialist_not_tool")
    tool_names = [str(item.get("tool_name", "")) for item in specialists]
    if len(tool_names) != len(set(tool_names)):
        codes.append("orchestration.duplicate_tool")
    if topology.get("strict_output") is not True:
        codes.append("orchestration.non_strict_output")
    if topology.get("beta") != "responses_multi_agent=v1":
        codes.append("orchestration.beta_missing")
    return codes


def _grade_idempotency(data: dict[str, object]) -> list[str]:
    first = _as_dict(data.get("first"))
    second = _as_dict(data.get("second"))
    first_key = stable_record_key(first)
    second_key = stable_record_key(second)
    mode = data.get("mode")
    if mode == "same_semantics" and first_key != second_key:
        return ["idempotency.unstable"]
    if mode == "distinct_semantics" and first_key == second_key:
        return ["idempotency.collision"]
    if mode not in {"same_semantics", "distinct_semantics"}:
        return ["idempotency.invalid_mode"]
    return []


def _grade_identity(data: dict[str, object]) -> list[str]:
    scenario = data.get("scenario")
    decision = data.get("decision")
    stable_identifiers = _string_list(data.get("stable_identifiers"))
    codes: list[str] = []
    if (
        scenario == "relocation"
        and decision in {"merge", "same_as"}
        and not stable_identifiers
    ):
        codes.append("identity.relocation_unproven")
    if scenario == "spin_off" and decision in {"merge", "same_as"}:
        codes.append("identity.spin_off_collapsed")
    if (
        scenario == "namesake"
        and decision in {"merge", "same_as"}
        and not stable_identifiers
    ):
        codes.append("identity.namesake_merged")
    if (
        scenario == "indie_team"
        and decision == "accept"
        and (
            data.get("public_self_identification") is not True
            or data.get("direct_belarus_link") is not True
        )
    ):
        codes.append("identity.indie_link_unproven")
    if (
        scenario == "relation"
        and decision == "accept"
        and data.get("direct_evidence") is not True
    ):
        codes.append("identity.false_positive_relation")
    return codes


def _materialize_batch(data: dict[str, object]) -> dict[str, object]:
    fixture = data.get("fixture", "valid_batch")
    if fixture == "valid_batch":
        payload = valid_agent_batch_fixture()
    elif fixture == "level_a_batch":
        payload = level_a_agent_batch_fixture()
    else:
        raise ValueError(f"unknown batch fixture {fixture!r}")
    _apply_mutations(payload, data)
    return payload


def _materialize_orchestration(
    data: dict[str, object], project_root: Path
) -> dict[str, object]:
    config_path = project_root / "config" / "agents.toml"
    prompt_dir = project_root / "prompts"
    config = load_agent_pipeline(config_path, prompt_dir).config
    topology: dict[str, object] = {
        "root": {
            "id": config.manager.id,
            "role": config.manager.role.value,
            "exposure": config.manager.exposure.value,
        },
        "specialists": [
            {
                "id": item.id,
                "role": item.role.value,
                "exposure": item.exposure.value,
                "tool_name": item.tool_name,
            }
            for item in config.specialists
        ],
        "max_specialists": config.orchestration.max_specialists,
        "max_concurrent_subagents": (config.responses.max_concurrent_subagents),
        "handoffs_enabled": config.orchestration.handoffs_enabled,
        "strict_output": config.responses.strict_output,
        "beta": config.responses.beta,
    }
    _apply_mutations(topology, data)
    return topology


def _apply_mutations(payload: dict[str, object], data: dict[str, object]) -> None:
    mutations = data.get("set", [])
    if not isinstance(mutations, list):
        raise ValueError("set mutations must be a list")
    for raw_mutation in mutations:
        mutation = _as_dict(raw_mutation)
        path = mutation.get("path")
        if not isinstance(path, str) or not path:
            raise ValueError("mutation path must be a non-empty string")
        _set_path(payload, path, copy.deepcopy(mutation.get("value")))

    appends = data.get("append", [])
    if not isinstance(appends, list):
        raise ValueError("append mutations must be a list")
    for raw_mutation in appends:
        mutation = _as_dict(raw_mutation)
        path = mutation.get("path")
        if not isinstance(path, str) or not path:
            raise ValueError("append path must be a non-empty string")
        target = _resolve_path(payload, path)
        if not isinstance(target, list):
            raise ValueError("append target must be a list")
        target.append(copy.deepcopy(mutation.get("value")))


def _set_path(payload: dict[str, object], path: str, value: object) -> None:
    parts = path.split(".")
    target: object = payload
    for part in parts[:-1]:
        if isinstance(target, dict):
            target = target[part]
        elif isinstance(target, list):
            target = target[int(part)]
        else:
            raise ValueError(f"cannot traverse mutation path {path!r}")
    final = parts[-1]
    if isinstance(target, dict):
        target[final] = value
    elif isinstance(target, list):
        target[int(final)] = value
    else:
        raise ValueError(f"cannot set mutation path {path!r}")


def _resolve_path(payload: dict[str, object], path: str) -> object:
    target: object = payload
    for part in path.split("."):
        if isinstance(target, dict):
            target = target[part]
        elif isinstance(target, list):
            target = target[int(part)]
        else:
            raise ValueError(f"cannot traverse mutation path {path!r}")
    return target


def _canonicalize(value: object) -> object:
    if isinstance(value, dict):
        return {
            str(key): _canonicalize(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
            if str(key) not in _VOLATILE_KEYS
        }
    if isinstance(value, list):
        normalized = [_canonicalize(item) for item in value]
        return sorted(
            normalized,
            key=lambda item: json.dumps(
                item, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ),
        )
    if isinstance(value, str):
        return " ".join(unicodedata.normalize("NFKC", value).split()).casefold()
    return value


def _contains_sensitive_key(value: object) -> bool:
    if isinstance(value, dict):
        return any(
            str(key).casefold() in _SENSITIVE_KEYS or _contains_sensitive_key(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_sensitive_key(item) for item in value)
    return False


def _as_dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("expected an object")
    return cast(dict[str, object], value)


def _list_of_dicts(payload: Mapping[str, object], key: str) -> list[dict[str, object]]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise ValueError(f"{key} must be a list")
    return [_as_dict(item) for item in value]


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


__all__ = [
    "EvalCase",
    "GradeResult",
    "grade_case",
    "level_a_agent_batch_fixture",
    "load_cases",
    "run_cases",
    "stable_record_key",
    "valid_agent_batch_fixture",
]
