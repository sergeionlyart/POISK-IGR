from __future__ import annotations

import sys
from importlib import import_module
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CASES_PATH = PROJECT_ROOT / "evals" / "cases.jsonl"
sys.path.insert(0, str(PROJECT_ROOT))
_graders = import_module("evals.graders")
_runner = import_module("evals.run_local")
load_cases = _graders.load_cases
run_cases = _graders.run_cases
stable_record_key = _graders.stable_record_key
result_payload = _runner.result_payload


def test_eval_suite_has_required_coverage() -> None:
    cases = load_cases(CASES_PATH)
    categories = {case.category for case in cases}
    tags = {tag for case in cases for tag in case.tags}

    assert len(cases) >= 30
    assert categories == {
        "schema",
        "evidence",
        "privacy",
        "orchestration",
        "idempotency",
        "identity",
    }
    assert {
        "relocation",
        "spin-off",
        "namesake",
        "indie-team",
        "false-positive",
        "handoff",
        "tools",
        "data-broker",
    }.issubset(tags)


def test_all_offline_eval_expectations_match() -> None:
    cases = load_cases(CASES_PATH)
    results = run_cases(cases, PROJECT_ROOT)
    mismatches = [item for item in results if not item.matches_expected]

    assert not mismatches
    assert any(not item.passed for item in results)
    assert any(item.passed for item in results)


def test_eval_summary_is_deterministic() -> None:
    results = run_cases(load_cases(CASES_PATH), PROJECT_ROOT)

    assert result_payload(results) == result_payload(results)
    assert result_payload(results)["mismatched"] == 0


def test_idempotency_key_ignores_only_volatile_and_cosmetic_changes() -> None:
    first = {
        "name": "Example Studio",
        "roles": ["developer", "co-development"],
        "run_id": "run:one",
    }
    replay = {
        "name": "  example   studio ",
        "roles": ["co-development", "DEVELOPER"],
        "run_id": "run:two",
    }
    changed = {
        "name": "Example Studio",
        "roles": ["publisher"],
        "run_id": "run:two",
    }

    assert stable_record_key(first) == stable_record_key(replay)
    assert stable_record_key(first) != stable_record_key(changed)
