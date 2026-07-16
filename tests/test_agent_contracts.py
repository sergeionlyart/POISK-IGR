from __future__ import annotations

import json
import sys
from importlib import import_module
from pathlib import Path

import pytest
from agents.agent_output import AgentOutputSchema
from pydantic import ValidationError

from by_gamedev_registry.agent_contracts import AgentBatch
from by_gamedev_registry.agents_runtime import (
    build_agents_sdk_bundle,
    build_responses_multi_agent_request,
    load_agent_pipeline,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
_graders = import_module("evals.graders")
level_a_agent_batch_fixture = _graders.level_a_agent_batch_fixture
valid_agent_batch_fixture = _graders.valid_agent_batch_fixture


def test_minimal_agent_batch_is_valid() -> None:
    batch = AgentBatch.model_validate(valid_agent_batch_fixture())

    assert batch.schema_version == "1.0"
    assert batch.claims[0].evidence_ids == ["evidence:official:001"]


def test_level_a_requires_independent_source_mix() -> None:
    valid = level_a_agent_batch_fixture()
    batch = AgentBatch.model_validate(valid)
    assert batch.claims[0].confidence.value == "A"

    invalid = level_a_agent_batch_fixture()
    invalid["evidence"][1]["independence_key"] = "studio.example"  # type: ignore[index]
    with pytest.raises(ValidationError, match="two independent sources"):
        AgentBatch.model_validate(invalid)


def test_agent_batch_rejects_extra_and_dangling_fields() -> None:
    extra = valid_agent_batch_fixture()
    extra["unexpected"] = True
    with pytest.raises(ValidationError):
        AgentBatch.model_validate(extra)

    dangling = valid_agent_batch_fixture()
    dangling["claims"][0]["subject_entity_id"] = "company:unknown"  # type: ignore[index]
    with pytest.raises(ValidationError, match="subject_entity_id is unknown"):
        AgentBatch.model_validate(dangling)


def test_checked_in_schema_matches_pydantic_contract() -> None:
    schema_path = PROJECT_ROOT / "schemas" / "agent_batch.schema.json"
    checked_in = json.loads(schema_path.read_text(encoding="utf-8"))
    generated = AgentBatch.model_json_schema(mode="serialization")

    assert checked_in == generated
    assert AgentOutputSchema(AgentBatch).is_strict_json_schema()
    object_schemas = [
        item for item in checked_in["$defs"].values() if item.get("type") == "object"
    ]
    assert checked_in["additionalProperties"] is False
    assert all(item["additionalProperties"] is False for item in object_schemas)


def test_responses_builder_is_pure_bounded_and_strict() -> None:
    pipeline = load_agent_pipeline()
    first = build_responses_multi_agent_request("  Research candidate  ", pipeline)
    second = build_responses_multi_agent_request("Research candidate", pipeline)

    assert first == second
    assert first["betas"] == ["responses_multi_agent=v1"]
    assert first["multi_agent"] == {
        "enabled": True,
        "max_concurrent_subagents": 3,
    }
    assert first["store"] is False
    assert first["text"]["format"]["strict"] is True  # type: ignore[index]
    assert "api_key" not in json.dumps(first).casefold()


def test_responses_builder_rejects_non_strict_function_tool() -> None:
    pipeline = load_agent_pipeline()
    tool: dict[str, object] = {
        "type": "function",
        "name": "unsafe",
        "strict": False,
        "parameters": {
            "type": "object",
            "additionalProperties": False,
            "properties": {},
            "required": [],
        },
    }

    with pytest.raises(ValueError, match="strict functions"):
        build_responses_multi_agent_request("task", pipeline, [tool])


def test_agents_sdk_fallback_uses_specialist_tools_not_handoffs() -> None:
    pipeline = load_agent_pipeline()
    bundle = build_agents_sdk_bundle(pipeline)

    assert bundle.manager.handoffs == []
    assert len(bundle.specialists) == 3
    assert all(specialist.handoffs == [] for specialist in bundle.specialists)
    assert all(
        specialist.output_type is AgentBatch for specialist in bundle.specialists
    )
    assert bundle.manager.output_type is AgentBatch
    assert [tool.name for tool in bundle.manager.tools] == [
        "research_companies_and_games",
        "research_people_and_contacts",
        "review_evidence_and_identity",
    ]
    assert all(tool.strict_json_schema for tool in bundle.manager.tools)
    assert all(
        tool.params_json_schema["additionalProperties"] is False
        for tool in bundle.manager.tools
    )


def test_agents_sdk_trace_config_excludes_sensitive_data() -> None:
    bundle = build_agents_sdk_bundle(load_agent_pipeline())

    assert bundle.run_config.tracing_disabled is False
    assert bundle.run_config.trace_include_sensitive_data is False
    assert bundle.run_config.trace_metadata == {
        "pipeline": "by_gamedev_registry",
        "orchestration": "manager_as_tools",
        "source_policy": "public_professional_only",
    }


def test_prompts_encode_research_safety_boundary() -> None:
    pipeline = load_agent_pipeline()
    combined = "\n".join(pipeline.instructions.values()).casefold()

    assert "data broker" in combined
    assert "guessed" in combined
    assert "spin-off" in combined
    assert "human review" in combined
