"""In-memory LangGraph definitions for Baseline, Optimal, and MAS."""

import json
import logging
import operator
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ValidationError

from rcannon.contracts import RCAReport
from rcannon.observability import schema_valid, stage, traced
from rcannon.workflows.mas_schemas import (
    ConfigurationReport,
    EventsReport,
    NetworkingReport,
    TelemetryReport,
)
from rcannon.workflows.openai_client import (
    OpenAICompatibleClient,
    TokenUsage,
    WorkflowExecutionError,
    WorkflowModelSelectionError,
)
from rcannon.workflows.prompts import load_prompt


logger = logging.getLogger(__name__)


class BaselineState(TypedDict, total=False):
    context: dict[str, Any]
    result: str
    usages: Annotated[list[TokenUsage | None], operator.add]


class OptimalState(TypedDict, total=False):
    context: dict[str, Any]
    report: RCAReport
    usages: Annotated[list[TokenUsage | None], operator.add]


class MASState(TypedDict, total=False):
    context: dict[str, Any]
    config_report: dict[str, Any] | None
    network_report: dict[str, Any] | None
    events_report: dict[str, Any] | None
    telemetry_report: dict[str, Any] | None
    report: RCAReport
    usages: Annotated[list[TokenUsage | None], operator.add]


def _parse_json_object(
    raw_text: str, *, stage: str | None = None
) -> dict[str, Any]:
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        if stage is not None:
            logger.warning(
                "RCA report parse failed stage=%s reason=invalid_json",
                stage,
            )
        raise WorkflowExecutionError(
            f"Model output is not valid JSON ({exc.msg})."
        ) from None
    if not isinstance(parsed, dict):
        if stage is not None:
            logger.warning(
                "RCA report parse failed stage=%s reason=non_object_json",
                stage,
            )
        raise WorkflowExecutionError(
            "Model output must be a single JSON object."
        )
    return parsed


def _parse_rca_report(raw_text: str, *, stage: str) -> RCAReport:
    try:
        parsed = _parse_json_object(raw_text, stage=stage)
        report = RCAReport.model_validate(parsed)
    except WorkflowExecutionError:
        schema_valid(False)
        raise
    except ValidationError as exc:
        schema_valid(False)
        logger.warning(
            "RCA report validation failed stage=%s error_count=%d",
            stage,
            exc.error_count(),
        )
        raise WorkflowExecutionError(
            f"Model output failed RCA report validation ({exc.error_count()} "
            "errors)."
        ) from None
    schema_valid(True)
    return report


def build_baseline_graph(client: OpenAICompatibleClient):
    """Compile the in-memory Baseline LangGraph workflow."""
    system_prompt = load_prompt("baseline.txt")

    @traced("rcannon.agent.baseline", agent="baseline")
    async def run_baseline(state: BaselineState) -> dict[str, Any]:
        user_prompt = json.dumps({"context": state["context"]}, indent=2)
        completion = await client.complete(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
        )
        return {
            "result": completion.content.strip(),
            "usages": [completion.usage],
        }

    graph = StateGraph(BaselineState)
    graph.add_node("baseline", run_baseline)
    graph.add_edge(START, "baseline")
    graph.add_edge("baseline", END)
    return graph.compile()


def build_optimal_graph(client: OpenAICompatibleClient):
    """Compile the in-memory Optimal LangGraph workflow."""
    system_prompt = load_prompt("optimal.md")

    @traced("rcannon.agent.optimal", agent="optimal")
    async def run_optimal(state: OptimalState) -> dict[str, Any]:
        user_prompt = json.dumps({"context": state["context"]}, indent=2)
        completion = await client.complete(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
        )
        return {
            "report": _parse_rca_report(
                completion.content, stage="optimal"
            ),
            "usages": [completion.usage],
        }

    graph = StateGraph(OptimalState)
    graph.add_node("optimal", run_optimal)
    graph.add_edge(START, "optimal")
    graph.add_edge("optimal", END)
    return graph.compile()


def build_mas_graph(client: OpenAICompatibleClient):
    """Compile the in-memory MAS LangGraph workflow."""
    config_prompt = load_prompt("mas/01-config.md")
    network_prompt = load_prompt("mas/02-network.md")
    events_prompt = load_prompt("mas/03-events.md")
    telemetry_prompt = load_prompt("mas/04-telemetry.md")
    synthesizer_prompt = load_prompt("mas/report-synthesizer.md")

    async def run_specialist(
        *,
        specialist_name: str,
        system_prompt: str,
        payload: dict[str, Any],
        schema_cls: type[BaseModel],
        state_key: str,
    ) -> dict[str, Any]:
        completion = None
        try:
            with stage(
                f"rcannon.agent.{specialist_name}", agent=specialist_name,
            ):
                completion = await client.complete(
                    system_prompt=system_prompt,
                    user_prompt=json.dumps(payload, indent=2),
                )
                data = _parse_json_object(completion.content)
                validated = schema_cls.model_validate(data)
            return {
                state_key: validated.model_dump(mode="json"),
                "usages": [completion.usage],
            }
        except WorkflowModelSelectionError:
            raise
        except (WorkflowExecutionError, ValidationError) as exc:
            reason = (
                "validation_error"
                if isinstance(exc, ValidationError)
                else "execution_error"
            )
            logger.warning(
                "MAS specialist omitted specialist=%s reason=%s",
                specialist_name,
                reason,
            )
            usage = completion.usage if completion is not None else None
            return {state_key: None, "usages": [usage]}

    async def run_config(state: MASState) -> dict[str, Any]:
        ctx = state["context"]
        return await run_specialist(
            specialist_name="configuration",
            system_prompt=config_prompt,
            payload={"resources": ctx["resources"]},
            schema_cls=ConfigurationReport,
            state_key="config_report",
        )

    async def run_network(state: MASState) -> dict[str, Any]:
        ctx = state["context"]
        return await run_specialist(
            specialist_name="networking",
            system_prompt=network_prompt,
            payload={
                "resources": ctx["resources"],
                "checks": ctx["checks"],
                "flow_logs": ctx["flow_logs"],
            },
            schema_cls=NetworkingReport,
            state_key="network_report",
        )

    async def run_events(state: MASState) -> dict[str, Any]:
        ctx = state["context"]
        return await run_specialist(
            specialist_name="events",
            system_prompt=events_prompt,
            payload={"logs": ctx["logs"], "events": ctx["events"]},
            schema_cls=EventsReport,
            state_key="events_report",
        )

    async def run_telemetry(state: MASState) -> dict[str, Any]:
        ctx = state["context"]
        return await run_specialist(
            specialist_name="telemetry",
            system_prompt=telemetry_prompt,
            payload={
                "metrics": ctx["metrics"],
                "time_window": ctx["time_window"],
                "resource_limits": ctx["resource_limits"],
            },
            schema_cls=TelemetryReport,
            state_key="telemetry_report",
        )

    @traced("rcannon.agent.report_synthesizer", agent="report_synthesizer")
    async def run_synthesizer(state: MASState) -> dict[str, Any]:
        ordered_keys = (
            "config_report",
            "network_report",
            "events_report",
            "telemetry_report",
        )
        agent_reports = [
            state[key] for key in ordered_keys if state.get(key) is not None
        ]
        if len(agent_reports) < len(ordered_keys):
            logger.warning(
                "MAS synthesizer running with partial specialists "
                "included=%d total=%d",
                len(agent_reports),
                len(ordered_keys),
            )
        user_prompt = json.dumps(
            {
                "context": state["context"],
                "agent_reports": agent_reports,
            },
            indent=2,
        )
        completion = await client.complete(
            system_prompt=synthesizer_prompt,
            user_prompt=user_prompt,
        )
        return {
            "report": _parse_rca_report(
                completion.content, stage="report_synthesizer"
            ),
            "usages": [completion.usage],
        }

    graph = StateGraph(MASState)
    graph.add_node("configuration", run_config)
    graph.add_node("networking", run_network)
    graph.add_node("events", run_events)
    graph.add_node("telemetry", run_telemetry)
    graph.add_node("report_synthesizer", run_synthesizer)

    specialists = ["configuration", "networking", "events", "telemetry"]
    for specialist in specialists:
        graph.add_edge(START, specialist)
    graph.add_edge(specialists, "report_synthesizer")

    graph.add_edge("report_synthesizer", END)
    return graph.compile()
