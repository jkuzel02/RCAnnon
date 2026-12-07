"""Offline tests for AnalysisService.analyze_with_metrics."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from rcannon.config import Settings
from rcannon.contracts import IncidentContext, RCAReport, Workflow
from rcannon.workflows.service import AnalysisService


def _make_settings(default_workflow: str = "balanced") -> Settings:
    return Settings(
        openai_api_key="test-key",
        openai_base_url="https://example.invalid/v1",
        openai_model="test-model",
        default_workflow=default_workflow,
    )


def _make_context() -> IncidentContext:
    return IncidentContext(
        incident="API pod OOMKilled under normal load.",
    )


def _valid_rca_json() -> str:
    return json.dumps(
        {
            "cause": "Memory limit is too low for the workload.",
            "causal_chain": "64Mi limit -> 128Mi alloc -> OOMKilled.",
            "supporting_evidence": [
                "Deployment/api spec.template.spec.containers[0].resources",
            ],
            "remediation": "Increase memory limit above 128Mi.",
            "recovery_check": "Pod stays Running without OOMKilled.",
        }
    )


def _specialist_json(key: str) -> str:
    if key == "config":
        return json.dumps(
            {
                "agent": "configuration",
                "anomalies": [],
                "suspicious_resources": [],
                "preliminary_assessment": "config assessment",
            }
        )
    if key == "network":
        return json.dumps(
            {
                "agent": "networking",
                "network_findings": [],
                "preliminary_assessment": "network assessment",
            }
        )
    if key == "events":
        return json.dumps(
            {
                "agent": "events",
                "timeline": [],
                "error_events": [],
                "log_patterns": [],
                "preliminary_assessment": "events assessment",
            }
        )
    return json.dumps(
        {
            "agent": "telemetry",
            "saturation_indicators": [],
            "anomalous_pods": [],
            "node_pressure": False,
            "preliminary_assessment": "telemetry assessment",
        }
    )


class _FakeCompletions:
    def __init__(self, responses: list[tuple[str, dict[str, int] | None]]):
        self._responses = list(responses)
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        content, usage_dict = self._responses.pop(0)
        usage = (
            SimpleNamespace(**usage_dict) if usage_dict is not None else None
        )
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=content),
                    finish_reason="stop",
                )
            ],
            usage=usage,
        )


class _FakeClient:
    def __init__(self, responses: list[tuple[str, dict[str, int] | None]]):
        self.chat = SimpleNamespace(completions=_FakeCompletions(responses))

    async def close(self) -> None:
        return None


@pytest.mark.anyio
async def test_analyze_with_metrics_aggregates_mas_usage_and_timing() -> None:
    responses = [
        (_specialist_json("config"), {
         "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}),
        (_specialist_json("network"), {
         "prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30}),
        (_specialist_json("events"), {
         "prompt_tokens": 30, "completion_tokens": 15, "total_tokens": 45}),
        (_specialist_json("telemetry"), {
         "prompt_tokens": 40, "completion_tokens": 20, "total_tokens": 60}),
        (_valid_rca_json(), {"prompt_tokens": 50,
         "completion_tokens": 25, "total_tokens": 75}),
    ]
    service = AnalysisService(_make_settings(), client=_FakeClient(responses))
    result = await service.analyze_with_metrics(_make_context(), Workflow.DEEP)

    assert isinstance(result.output, RCAReport)
    assert result.latency_ms >= 0.0
    assert result.usage_status == "complete"
    assert result.token_usage is not None
    assert result.token_usage.prompt_tokens == 150
    assert result.token_usage.completion_tokens == 75
    assert result.token_usage.total_tokens == 225


@pytest.mark.anyio
async def test_analyze_with_metrics_marks_partial_and_unknown_usage() -> None:
    partial_responses = [
        (_specialist_json("config"), {
         "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}),
        (_specialist_json("network"), None),
        (_specialist_json("events"), {
         "prompt_tokens": 30, "completion_tokens": 15, "total_tokens": 45}),
        (_specialist_json("telemetry"), None),
        (_valid_rca_json(), {"prompt_tokens": 50,
         "completion_tokens": 25, "total_tokens": 75}),
    ]
    service_partial = AnalysisService(
        _make_settings(), client=_FakeClient(partial_responses)
    )
    partial_result = await service_partial.analyze_with_metrics(
        _make_context(), Workflow.DEEP
    )
    assert partial_result.usage_status == "partial"
    assert partial_result.token_usage is not None
    assert partial_result.token_usage.total_tokens == 135

    unknown_responses = [(_valid_rca_json(), None)]
    service_unknown = AnalysisService(
        _make_settings(), client=_FakeClient(unknown_responses)
    )
    unknown_result = await service_unknown.analyze_with_metrics(
        _make_context(), Workflow.BALANCED
    )
    assert unknown_result.usage_status == "unknown"
    assert unknown_result.token_usage is None


@pytest.mark.anyio
async def test_analyze_preserves_signature_and_no_cross_request_state() -> (
    None
):
    responses = [
        (_valid_rca_json(), {"prompt_tokens": 10,
         "completion_tokens": 5, "total_tokens": 15}),
        ("Baseline free text", {"prompt_tokens": 4,
         "completion_tokens": 2, "total_tokens": 6}),
    ]
    service = AnalysisService(_make_settings(), client=_FakeClient(responses))
    first = await service.analyze(_make_context(), Workflow.BALANCED)
    second = await service.analyze_with_metrics(
        _make_context(), Workflow.QUICK
    )

    assert isinstance(first, RCAReport)
    assert second.output == "Baseline free text"
    assert second.usage_status == "complete"
    assert second.token_usage is not None
    assert second.token_usage.total_tokens == 6


@pytest.mark.anyio
async def test_mas_preserves_usage_when_specialist_returns_malformed_json(
) -> None:
    u1 = {"prompt_tokens": 11, "completion_tokens": 3, "total_tokens": 14}
    u2 = {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14}
    u3 = {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30}
    responses = [
        ("not-valid-json", u1),
        ("not-valid-json", u2),
        ("not-valid-json", u2),
        ("not-valid-json", u2),
        (_valid_rca_json(), u3),
    ]
    service = AnalysisService(_make_settings(), client=_FakeClient(responses))
    result = await service.analyze_with_metrics(_make_context(), Workflow.DEEP)
    assert result.usage_status == "complete"
    assert result.token_usage is not None
    assert result.token_usage.prompt_tokens == 61
    assert result.token_usage.completion_tokens == 25
    assert result.token_usage.total_tokens == 86
