"""Verify allowlisted telemetry against the real analysis paths."""

from pathlib import Path
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)
from opentelemetry.sdk.trace.export import SpanExportResult

from rcannon.config import Settings
from rcannon.evidence import _read
from rcannon.observability import Telemetry
from rcannon.server import create_app
from rcannon.service import RCAnnonService
from rcannon.workflows.service import AnalysisService


def analyze(monkeypatch, telemetry, *, fail=False, mcp=False, ui=False,
            before_shutdown=None):
    monkeypatch.setattr(Telemetry, "from_env", lambda: telemetry)
    settings = Settings(
        rcannon_api_token="private-bearer",
        openai_api_key="private-provider-key",
        openai_model="gpt-4o-mini",
        openai_base_url="https://example.invalid/v1",
        rcannon_kubeconfig_file=Path("/tmp/private-kubeconfig"),
        enable_local_mcp=mcp,
    )
    completion = AsyncMock(return_value=SimpleNamespace(
        choices=[SimpleNamespace(
            finish_reason="stop",
            message=SimpleNamespace(content="private-output"),
        )],
        usage=SimpleNamespace(
            prompt_tokens=13, completion_tokens=7, total_tokens=20,
        ),
    ))
    if fail:
        completion.side_effect = RuntimeError("private-provider-error")
    analyzer = AnalysisService(settings, client=SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=completion)),
    ))
    service = RCAnnonService(
        settings,
        analysis_service=analyzer,
        k8s_client_factory=lambda _: (None, None, None),
        collector=lambda **_: _read("logs", lambda **_: {
            "logs": [{"message": "private-pod-log token=[REDACTED]"}],
        }, namespace="private-namespace"),
    )
    arguments = {
        "namespace": "private-namespace",
        "incident": "Why is pod private-incident crashing?",
        "workflow": "quick",
    }
    with TestClient(
        create_app(settings, service=service),
        base_url="http://127.0.0.1:8000", client=("127.0.0.1", 12345),
    ) as client:
        if mcp:
            response = client.post(
                "/mcp",
                headers={"Accept": "application/json, text/event-stream"},
                json={
                    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "analyze_incident",
                               "arguments": arguments},
                },
            )
        elif ui:
            response = client.post(
                "/ui/analyze", json=arguments,
                headers={"Origin": "http://127.0.0.1:8000"},
            )
        else:
            response = client.post(
                "/api/analyze", json=arguments,
                headers={"Authorization": "Bearer private-bearer"},
            )
        if before_shutdown is not None:
            before_shutdown(response)
        return response


def test_rest_analysis_exports_linked_spans_and_safe_metrics(monkeypatch):
    spans = InMemorySpanExporter()
    metrics = InMemoryMetricReader()
    telemetry = Telemetry(span_exporter=spans, metric_reader=metrics)

    assert analyze(monkeypatch, telemetry).status_code == 200
    finished = {span.name: span for span in spans.get_finished_spans()}
    parents = {
        "rcannon.evidence.collect": "rcannon.request",
        "rcannon.workflow.run": "rcannon.request",
        "rcannon.agent.baseline": "rcannon.workflow.run",
        "gen_ai.chat": "rcannon.agent.baseline",
        "k8s.api.read": "rcannon.evidence.collect",
    }
    for child, parent in parents.items():
        assert finished[child].parent == finished[parent].context
    model_attrs = finished["gen_ai.chat"].attributes
    assert model_attrs["gen_ai.usage.input_tokens"] == 13
    for name, peer in (
        ("gen_ai.chat", "model-provider"),
        ("k8s.api.read", "kubernetes-api"),
    ):
        assert finished[name].kind.name == "CLIENT"
        assert finished[name].attributes["peer.service"] == peer
    evidence_attrs = finished["rcannon.evidence.collect"].attributes
    assert evidence_attrs["rcannon.evidence.redacted_count"] == 1
    exported = metrics.get_metrics_data().to_json()
    assert "rcannon.rca.duration" in exported
    assert "gen_ai.client.token.usage" in exported
    assert "private-" not in exported
    assert all("private-" not in span.to_json() for span in finished.values())


def test_error_spans_omit_exception_payload(monkeypatch):
    spans = InMemorySpanExporter()
    telemetry = Telemetry(span_exporter=spans)

    assert analyze(monkeypatch, telemetry, fail=True).status_code == 500
    finished = spans.get_finished_spans()
    assert any(span.status.status_code.name == "ERROR" for span in finished)
    assert all("private-" not in span.to_json() for span in finished)


def test_mcp_analysis_preserves_request_context(monkeypatch):
    spans = InMemorySpanExporter()
    telemetry = Telemetry(span_exporter=spans)
    response = analyze(monkeypatch, telemetry, mcp=True)
    assert response.status_code == 200
    assert "private-output" in response.text
    finished = {span.name: span for span in spans.get_finished_spans()}
    root = finished["rcannon.request"]
    tool = finished["rcannon.mcp.analyze_incident"]
    assert root.attributes["rcannon.entrypoint"] == "mcp"
    assert tool.parent == root.context
    assert finished["rcannon.evidence.collect"].parent == tool.context


def test_ui_internal_dispatch_counts_only_one_request(monkeypatch):
    spans = InMemorySpanExporter()
    telemetry = Telemetry(span_exporter=spans)
    assert analyze(monkeypatch, telemetry, ui=True).status_code == 200
    roots = [
        span for span in spans.get_finished_spans()
        if span.name == "rcannon.request"
    ]
    assert len(roots) == 1
    assert roots[0].attributes["rcannon.entrypoint"] == "ui"
    assert roots[0].attributes["rcannon.workflow"] == "quick"


def test_failed_export_cannot_hold_up_analysis_response(monkeypatch):
    release = threading.Event()
    exported = threading.Event()

    class FailedExporter(InMemorySpanExporter):
        def export(self, spans):
            exported.set()
            release.wait(timeout=10)
            return SpanExportResult.FAILURE

    telemetry = Telemetry(span_exporter=FailedExporter(), batch=True)

    def after_response(response):
        try:
            assert response.status_code == 200
            assert exported.wait(timeout=8)
            assert not release.is_set()
        finally:
            release.set()

    analyze(monkeypatch, telemetry, before_shutdown=after_response)


def test_missing_endpoint_disables_exporters(monkeypatch):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    assert Telemetry.from_env() is None
