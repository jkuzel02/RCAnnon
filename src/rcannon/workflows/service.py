"""Stateless analysis service selecting Baseline, Optimal, or MAS."""

from typing import Any

import httpx

from rcannon.config import Settings
from rcannon.contracts import IncidentContext, RCAReport, Workflow
from rcannon.workflows.graphs import (
    build_baseline_graph,
    build_mas_graph,
    build_optimal_graph,
)
from rcannon.workflows.openai_client import OpenAICompatibleClient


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
            Workflow.BASE: build_baseline_graph(self._adapter),
            Workflow.OPTIMAL: build_optimal_graph(self._adapter),
            Workflow.MAS: build_mas_graph(self._adapter),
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
        selected = (
            self._settings.default_workflow
            if workflow is None
            else Workflow(workflow)
        )
        validated_context = IncidentContext.model_validate(context)
        context_payload = validated_context.model_dump(mode="json")

        graph = self._graphs[selected]
        output = await graph.ainvoke({"context": context_payload})
        if selected == Workflow.BASE:
            return output["result"]
        return output["report"]
