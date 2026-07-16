"""Offline builders for Responses multi-agent and Agents SDK runtimes.

This module deliberately creates configuration objects only.  It never creates an
OpenAI client, reads credentials, starts a runner, or performs a network request.
"""

from __future__ import annotations

import copy
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from by_gamedev_registry.agent_contracts import AgentBatch, SpecialistTask

if TYPE_CHECKING:
    from agents import Agent, RunConfig

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "agents.toml"
DEFAULT_PROMPT_DIR = PROJECT_ROOT / "prompts"

AgentName = Annotated[
    str,
    Field(min_length=3, max_length=80, pattern=r"^[a-z][a-z0-9_]+$"),
]


class ConfigModel(BaseModel):
    """Closed configuration model used by all runtime builders."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
    )


class AgentRole(StrEnum):
    """Supported ownership roles."""

    MANAGER = "manager"
    SPECIALIST = "specialist"


class AgentExposure(StrEnum):
    """How an agent is exposed to the root."""

    ROOT = "root"
    TOOL = "tool"


class ResponsesSettings(ConfigModel):
    """Responses API beta request settings."""

    model: Annotated[str, Field(min_length=1, max_length=120)]
    beta: Literal["responses_multi_agent=v1"]
    max_concurrent_subagents: Annotated[int, Field(ge=1, le=3)]
    store: Literal[False]
    strict_output: Literal[True]


class OrchestrationSettings(ConfigModel):
    """Manager ownership and bounded-delegation policy."""

    mode: Literal["manager_as_tools"]
    root_id: AgentName
    max_specialists: Annotated[int, Field(ge=1, le=3)]
    handoffs_enabled: Literal[False]


class AgentsSdkSettings(ConfigModel):
    """Offline Agents SDK construction limits."""

    manager_max_turns: Annotated[int, Field(ge=1, le=100)]
    specialist_max_turns: Annotated[int, Field(ge=1, le=50)]


class TracingSettings(ConfigModel):
    """Trace defaults that explicitly exclude source/contact content."""

    enabled: bool
    workflow_name: Annotated[str, Field(min_length=1, max_length=120)]
    include_sensitive_data: Literal[False]


class AgentSpec(ConfigModel):
    """One manager or specialist definition."""

    id: AgentName
    name: Annotated[str, Field(min_length=1, max_length=120)]
    role: AgentRole
    exposure: AgentExposure
    prompt_file: Annotated[str, Field(min_length=4, max_length=120)]
    description: Annotated[str, Field(min_length=1, max_length=500)]
    tool_name: Annotated[str, Field(max_length=80)]


class AgentPipelineConfig(ConfigModel):
    """Validated manager-and-specialists configuration."""

    schema_version: Literal[1]
    responses: ResponsesSettings
    orchestration: OrchestrationSettings
    agents_sdk: AgentsSdkSettings
    tracing: TracingSettings
    agents: tuple[AgentSpec, ...]

    @model_validator(mode="after")
    def validate_topology(self) -> Self:
        """Keep one manager, at most three specialist tools, and no handoffs."""

        managers = [item for item in self.agents if item.role is AgentRole.MANAGER]
        specialists = [
            item for item in self.agents if item.role is AgentRole.SPECIALIST
        ]
        if len(managers) != 1:
            raise ValueError("configuration requires exactly one manager")
        manager = managers[0]
        if manager.id != self.orchestration.root_id:
            raise ValueError("orchestration.root_id must identify the manager")
        if manager.exposure is not AgentExposure.ROOT or manager.tool_name:
            raise ValueError("manager must be the root and cannot be a tool")
        if not specialists:
            raise ValueError("configuration requires at least one specialist")
        if len(specialists) > self.orchestration.max_specialists:
            raise ValueError("specialist count exceeds max_specialists")
        if len(specialists) > self.responses.max_concurrent_subagents:
            raise ValueError("specialist count exceeds Responses concurrency")
        if any(item.exposure is not AgentExposure.TOOL for item in specialists):
            raise ValueError("every specialist must be exposed as a tool")
        tool_names = [item.tool_name for item in specialists]
        if any(not item for item in tool_names):
            raise ValueError("specialists require tool_name")
        if len(tool_names) != len(set(tool_names)):
            raise ValueError("specialist tool names must be unique")
        agent_ids = [item.id for item in self.agents]
        if len(agent_ids) != len(set(agent_ids)):
            raise ValueError("agent IDs must be unique")
        return self

    @property
    def manager(self) -> AgentSpec:
        """Return the sole manager definition."""

        return next(item for item in self.agents if item.role is AgentRole.MANAGER)

    @property
    def specialists(self) -> tuple[AgentSpec, ...]:
        """Return specialist definitions in deterministic config order."""

        return tuple(item for item in self.agents if item.role is AgentRole.SPECIALIST)


@dataclass(frozen=True)
class LoadedAgentPipeline:
    """Validated configuration plus immutable prompt text."""

    config: AgentPipelineConfig
    instructions: Mapping[str, str]

    def prompt_for(self, agent_id: str) -> str:
        """Return instructions for a configured agent."""

        try:
            return self.instructions[agent_id]
        except KeyError as exc:
            raise ValueError(f"prompt not loaded for agent {agent_id!r}") from exc


@dataclass(frozen=True)
class AgentsSdkBundle:
    """Constructed Agents SDK objects; running them is an explicit later action."""

    manager: Agent[None]
    specialists: tuple[Agent[None], ...]
    run_config: RunConfig
    manager_max_turns: int


def load_agent_pipeline(
    config_path: Path = DEFAULT_CONFIG_PATH,
    prompt_dir: Path = DEFAULT_PROMPT_DIR,
) -> LoadedAgentPipeline:
    """Read and validate local TOML plus prompt files without network access."""

    raw = tomllib.loads(config_path.read_text(encoding="utf-8"))
    config = AgentPipelineConfig.model_validate(raw)
    instructions: dict[str, str] = {}
    resolved_prompt_dir = prompt_dir.resolve()
    for spec in config.agents:
        prompt_path = (resolved_prompt_dir / spec.prompt_file).resolve()
        if prompt_path.parent != resolved_prompt_dir:
            raise ValueError("prompt_file must stay inside the prompt directory")
        prompt = prompt_path.read_text(encoding="utf-8").strip()
        if not prompt:
            raise ValueError(f"empty prompt for agent {spec.id!r}")
        instructions[spec.id] = prompt
    return LoadedAgentPipeline(config=config, instructions=instructions)


def build_responses_multi_agent_request(
    task: str,
    pipeline: LoadedAgentPipeline,
    tools: Sequence[dict[str, object]] = (),
) -> dict[str, object]:
    """Build deterministic ``client.beta.responses.create`` keyword arguments.

    The function is pure with respect to its arguments.  It does not instantiate a
    client and cannot submit the request.
    """

    normalized_task = task.strip()
    if not normalized_task:
        raise ValueError("task must not be empty")
    _validate_function_tools(tools)
    config = pipeline.config
    manager_instructions = _manager_instructions(pipeline)
    return {
        "model": config.responses.model,
        "input": [
            {"role": "developer", "content": manager_instructions},
            {"role": "user", "content": normalized_task},
        ],
        "multi_agent": {
            "enabled": True,
            "max_concurrent_subagents": (config.responses.max_concurrent_subagents),
        },
        "betas": [config.responses.beta],
        "store": config.responses.store,
        "tools": copy.deepcopy(list(tools)),
        "text": {
            "format": {
                "type": "json_schema",
                "name": "agent_batch",
                "strict": config.responses.strict_output,
                "schema": AgentBatch.model_json_schema(mode="serialization"),
            }
        },
    }


def build_agents_sdk_bundle(
    pipeline: LoadedAgentPipeline,
) -> AgentsSdkBundle:
    """Construct the manager-style Agents SDK fallback without running it."""

    from agents import Agent, RunConfig

    config = pipeline.config
    specialists: list[Agent[None]] = []
    for spec in config.specialists:
        specialists.append(
            Agent[None](
                name=spec.name,
                handoff_description=None,
                instructions=pipeline.prompt_for(spec.id),
                model=config.responses.model,
                tools=[],
                handoffs=[],
                output_type=AgentBatch,
            )
        )

    specialist_tools = [
        specialist.as_tool(
            tool_name=spec.tool_name,
            tool_description=spec.description,
            parameters=SpecialistTask,
            include_input_schema=True,
            max_turns=config.agents_sdk.specialist_max_turns,
        )
        for specialist, spec in zip(
            specialists,
            config.specialists,
            strict=True,
        )
    ]
    manager = Agent[None](
        name=config.manager.name,
        handoff_description=None,
        instructions=_manager_instructions(pipeline),
        model=config.responses.model,
        tools=specialist_tools,
        handoffs=[],
        output_type=AgentBatch,
    )
    run_config = RunConfig(
        tracing_disabled=not config.tracing.enabled,
        trace_include_sensitive_data=config.tracing.include_sensitive_data,
        workflow_name=config.tracing.workflow_name,
        trace_metadata={
            "pipeline": "by_gamedev_registry",
            "orchestration": config.orchestration.mode,
            "source_policy": "public_professional_only",
        },
    )
    return AgentsSdkBundle(
        manager=manager,
        specialists=tuple(specialists),
        run_config=run_config,
        manager_max_turns=config.agents_sdk.manager_max_turns,
    )


def build_agents_sdk_manager(
    pipeline: LoadedAgentPipeline,
) -> Agent[None]:
    """Return only the configured manager for callers that own run settings."""

    return build_agents_sdk_bundle(pipeline).manager


def _manager_instructions(pipeline: LoadedAgentPipeline) -> str:
    roster = "\n".join(
        f"- {spec.id}: tool `{spec.tool_name}`; {spec.description}"
        for spec in pipeline.config.specialists
    )
    return (
        f"{pipeline.prompt_for(pipeline.config.manager.id)}\n\n"
        "Configured specialist roster (never delegate outside it):\n"
        f"{roster}"
    )


def _validate_function_tools(tools: Sequence[dict[str, object]]) -> None:
    for tool in tools:
        if tool.get("type") != "function" or tool.get("strict") is not True:
            raise ValueError("Responses function tools must be strict functions")
        parameters = tool.get("parameters")
        if not isinstance(parameters, dict):
            raise ValueError("function tool requires an object parameters schema")
        if parameters.get("additionalProperties") is not False:
            raise ValueError("function tool parameters must forbid extra properties")


__all__ = [
    "AgentPipelineConfig",
    "AgentSpec",
    "AgentsSdkBundle",
    "DEFAULT_CONFIG_PATH",
    "DEFAULT_PROMPT_DIR",
    "LoadedAgentPipeline",
    "build_agents_sdk_bundle",
    "build_agents_sdk_manager",
    "build_responses_multi_agent_request",
    "load_agent_pipeline",
]
