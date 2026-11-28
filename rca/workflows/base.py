"""One-call baseline LangGraph RCA workflow using prompts/base.md."""

from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from rca.contracts.provider import CompleteFn

BASE_PROMPT_PATH = "base.md"

# total=False lets LangGraph start with only "context" and populate
# the hyphenated "root-cause" output key when diagnose finishes.
BaseWorkflowState = TypedDict(
    "BaseWorkflowState",
    {
        "context": dict[str, Any],
        "root-cause": str,
    },
    total=False,
)


def build_base_workflow(*, complete: CompleteFn) -> Any:
    """Build a minimal single-node compiled LangGraph for the baseline comparator."""
    # Validate provider callable eagerly at graph construction time.
    if not callable(complete):
        raise TypeError(
            "complete must be a callable accepting (prompt_path, payload) -> str."
        )

    def diagnose(state: BaseWorkflowState) -> BaseWorkflowState:
        # Baseline comparator returns raw text without schema checks.
        response = complete(BASE_PROMPT_PATH, {"context": state["context"]})
        return {"root-cause": response}

    # Wire a single-step linear graph: START -> diagnose -> END.
    graph = StateGraph(BaseWorkflowState)
    graph.add_node("diagnose", diagnose)
    graph.add_edge(START, "diagnose")
    graph.add_edge("diagnose", END)
    return graph.compile()
