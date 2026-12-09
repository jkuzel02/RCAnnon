"""Stateless analysis service selecting Baseline, Optimal, or MAS."""

from dataclasses import dataclass
import logging
import time
from typing import Any, Literal

import httpx
from pydantic import ValidationError

from rcannon.config import Settings
from rcannon.observability import stage
from rcannon.contracts import IncidentContext, RCAReport, Workflow
from rcannon.workflows.graphs import (
    build_baseline_graph,
    build_mas_graph,
    build_optimal_graph,
)
from rcannon.workflows.openai_client import (
    OpenAICompatibleClient,
    TokenUsage,
    WorkflowError,
    WorkflowModelSelectionError,
)


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AnalysisMetricsResult:
    """Workflow output with monotonic timing and token usage."""

    output: str | RCAReport
    latency_ms: float
    token_usage: TokenUsage | None
    usage_status: Literal["complete", "partial", "unknown"]


def _aggregate_usage(
    usages: list[TokenUsage | None],
) -> tuple[TokenUsage | None, Literal["complete", "partial", "unknown"]]:
    reported = [u for u in usages if u is not None]
    if not reported:
        return None, "unknown"
    total = TokenUsage(
        prompt_tokens=sum(u.prompt_tokens for u in reported),
        completion_tokens=sum(u.completion_tokens for u in reported),
        total_tokens=sum(u.total_tokens for u in reported),
    )
    if len(reported) < len(usages):
        return total, "partial"
    return total, "complete"


class AnalysisService:
    """Run in-memory LangGraph RCA workflows for validated incidents."""

    def __init__(
        self,
        settings: Settings,
        *,
        client: Any | None = None,
        http_client: httpx.AsyncClient | None = None,
        timeout: float = 90.0,
    ) -> None:
        self._settings = settings
        self._adapter = OpenAICompatibleClient(
            settings,
            client=client,
            http_client=http_client,
            timeout=timeout,
        )
        self._graphs = {
            Workflow.QUICK: build_baseline_graph(self._adapter),
            Workflow.BALANCED: build_optimal_graph(self._adapter),
            Workflow.DEEP: build_mas_graph(self._adapter),
        }

    async def __aenter__(self) -> "AnalysisService":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def close(self) -> None:
        """Close the underlying provider client if owned here."""
        await self._adapter.close()

    async def analyze(
        self,
        context: IncidentContext,
        workflow: Workflow | str | None = None,
    ) -> str | RCAReport:
        """Execute the selected workflow on a validated incident."""
        result = await self.analyze_with_metrics(context, workflow=workflow)
        return result.output

    async def analyze_with_metrics(
        self,
        context: IncidentContext,
        workflow: Workflow | str | None = None,
    ) -> AnalysisMetricsResult:
        """Run the selected workflow and return output with metrics."""
        try:
            selected = (
                self._settings.default_workflow
                if workflow is None
                else Workflow(workflow)
            )
        except ValueError:
            logger.warning("RCA workflow rejected reason=invalid_workflow")
            raise
        try:
            validated_context = IncidentContext.model_validate(context)
        except ValidationError:
            logger.warning(
                "RCA workflow rejected workflow=%s reason=invalid_context",
                selected.value,
            )
            raise
        context_payload = validated_context.model_dump(mode="json")

        graph = self._graphs[selected]
        logger.info("RCA workflow started workflow=%s", selected.value)
        started = time.perf_counter()
        try:
            with stage("rcannon.workflow.run"):
                output = await graph.ainvoke({"context": context_payload})
        except WorkflowError as exc:
            latency_ms = max(
                0.0, round((time.perf_counter() - started) * 1000.0, 3)
            )
            reason = (
                "invalid_model"
                if isinstance(exc, WorkflowModelSelectionError)
                else "workflow_error"
            )
            logger.error(
                "RCA workflow failed workflow=%s reason=%s "
                "error_type=%s duration_ms=%.1f",
                selected.value,
                reason,
                type(exc).__name__,
                latency_ms,
            )
            raise
        except Exception as exc:
            latency_ms = max(
                0.0, round((time.perf_counter() - started) * 1000.0, 3)
            )
            logger.error(
                "RCA workflow failed workflow=%s reason=unexpected_error "
                "error_type=%s duration_ms=%.1f",
                selected.value,
                type(exc).__name__,
                latency_ms,
            )
            raise
        latency_ms = max(
            0.0, round((time.perf_counter() - started) * 1000.0, 3)
        )

        token_usage, usage_status = _aggregate_usage(output.get("usages", []))
        result_output: str | RCAReport = (
            output["result"]
            if selected == Workflow.QUICK
            else output["report"]
        )
        logger.info(
            "RCA workflow completed workflow=%s duration_ms=%.1f "
            "usage_status=%s",
            selected.value,
            latency_ms,
            usage_status,
        )
        return AnalysisMetricsResult(
            output=result_output,
            latency_ms=latency_ms,
            token_usage=token_usage,
            usage_status=usage_status,
        )
