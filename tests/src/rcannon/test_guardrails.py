"""Offline tests for connectivity probe and off-topic guardrails."""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from rcannon.config import Settings
from rcannon.contracts import IncidentContext, RCAReport, Workflow
from rcannon.server import create_app
from rcannon.service import RCAnnonService


def _settings(
    *,
    token: str = "test-secret-token",
    namespaces: tuple[str, ...] = ("demo",),
) -> Settings:
    return Settings(
        openai_api_key="test-openai-key",
        rcannon_kubeconfig_file=Path("/tmp/fake-kubeconfig"),
        allowed_namespaces=namespaces,
        rcannon_api_token=token,
        enable_local_mcp=False,
    )


def _sample_report() -> RCAReport:
    return RCAReport(
        cause="Missing ConfigMap key",
        causal_chain=(
            "Pod references missing key -> CreateContainerConfigError"
        ),
        supporting_evidence=["Pod event: Error: couldn't find key"],
        remediation="Add the missing key to the ConfigMap.",
        recovery_check="Pod reaches Running/Ready.",
    )


class _SpyAnalysisService:
    def __init__(self) -> None:
        self.calls: list[tuple[IncidentContext, Workflow | str | None]] = []

    async def analyze(
        self,
        context: IncidentContext,
        workflow: Workflow | str | None = None,
    ) -> str | RCAReport:
        self.calls.append((context, workflow))
        if workflow == Workflow.QUICK:
            return "Baseline free-text RCA."
        return _sample_report()

    async def close(self) -> None:
        return None


def _spy_collector(calls: list[str]):
    def _collect(
        *,
        namespace: str,
        criteria: Any,
        core_api: Any,
        custom_api: Any,
    ) -> dict[str, list[dict[str, Any]]]:
        calls.append(namespace)
        return {
            "manifests": [{"kind": "Pod", "metadata": {"name": "api-0"}}],
            "events": [{"reason": "BackOff", "message": "Back-off"}],
            "logs": [],
            "metrics": [],
            "checks": [],
        }

    return _collect


def _fake_k8s_factory():
    class _DummyClient:
        def close(self) -> None:
            return None

    def _factory(_path: Path | None) -> tuple[Any, Any, Any]:
        return object(), object(), _DummyClient()

    return _factory


@pytest.mark.parametrize(
    "probe",
    [
        "test",
        "TEST",
        "  testing...  ",
        "trying!",
        "ping?",
        "hello test",
        "Hello, TEST!",
    ],
)
@pytest.mark.parametrize("workflow", ["quick", "balanced", "deep"])
def test_connectivity_probe_short_circuits_without_llm(
    probe: str, workflow: str
) -> None:
    spy_analysis = _SpyAnalysisService()
    collector_calls: list[str] = []
    service = RCAnnonService(
        _settings(),
        analysis_service=spy_analysis,
        collector=_spy_collector(collector_calls),
        k8s_client_factory=_fake_k8s_factory(),
    )
    app = create_app(_settings(), service=service)
    with TestClient(app) as client:
        resp = client.post(
            "/api/analyze",
            headers={"Authorization": "Bearer test-secret-token"},
            json={
                "namespace": "demo",
                "incident": probe,
                "workflow": workflow,
            },
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["workflow"] == workflow
    assert body["report"] == "\u2713 Works..."
    assert spy_analysis.calls == []
    assert collector_calls == []


def test_real_incident_containing_word_test_is_not_short_circuited() -> None:
    spy_analysis = _SpyAnalysisService()
    collector_calls: list[str] = []
    service = RCAnnonService(
        _settings(),
        analysis_service=spy_analysis,
        collector=_spy_collector(collector_calls),
        k8s_client_factory=_fake_k8s_factory(),
    )
    app = create_app(_settings(), service=service)
    with TestClient(app) as client:
        resp = client.post(
            "/api/analyze",
            headers={"Authorization": "Bearer test-secret-token"},
            json={
                "namespace": "demo",
                "incident": "test pod is crashing with OOMKilled",
                "workflow": "balanced",
            },
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["report"]["cause"] == "Missing ConfigMap key"
    assert len(spy_analysis.calls) == 1
    assert collector_calls == ["demo"]


@pytest.mark.parametrize(
    "query",
    [
        "What is the current weather in Brno?",
        "Tell me a joke",
        "Give me a recipe for pancakes",
        "What is the capital of France?",
        "Write a poem about autumn",
        "wtf",
        "asdf",
        "???",
        "12345",
        "lol",
        "how are you?",
        "what is 2 + 2?",
        "explain quantum mechanics",
        "summarize World War II",
        "buy milk and eggs",
    ],
)
@pytest.mark.parametrize("workflow", ["quick", "balanced", "deep"])
def test_off_topic_query_returns_polite_refusal(
    query: str, workflow: str
) -> None:
    spy_analysis = _SpyAnalysisService()
    collector_calls: list[str] = []
    service = RCAnnonService(
        _settings(),
        analysis_service=spy_analysis,
        collector=_spy_collector(collector_calls),
        k8s_client_factory=_fake_k8s_factory(),
    )
    app = create_app(_settings(), service=service)
    with TestClient(app) as client:
        resp = client.post(
            "/api/analyze",
            headers={"Authorization": "Bearer test-secret-token"},
            json={
                "namespace": "demo",
                "incident": query,
                "workflow": workflow,
            },
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["workflow"] == workflow
    assert isinstance(body["report"], str)
    assert "Kubernetes root cause analysis" in body["report"]
    assert spy_analysis.calls == []
    assert collector_calls == []


@pytest.mark.parametrize(
    "incident",
    [
        "app is slow",
        "503 errors",
        "pods crashing",
        "startup failed",
        "weather-api pod returning 503",
        "OOMKilled",
        "DNS timeout",
        "ContainerCreating",
        "example-api exits at startup",
        "PVC pending",
        "deployment rollout stuck",
        "checkout-api is down",
    ],
)
def test_real_kubernetes_symptoms_pass_off_topic_guardrail(
    incident: str,
) -> None:
    spy_analysis = _SpyAnalysisService()
    collector_calls: list[str] = []
    service = RCAnnonService(
        _settings(),
        analysis_service=spy_analysis,
        collector=_spy_collector(collector_calls),
        k8s_client_factory=_fake_k8s_factory(),
    )
    app = create_app(_settings(), service=service)
    with TestClient(app) as client:
        resp = client.post(
            "/api/analyze",
            headers={"Authorization": "Bearer test-secret-token"},
            json={
                "namespace": "demo",
                "incident": incident,
                "workflow": "balanced",
            },
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["report"]["cause"] == "Missing ConfigMap key"
    assert len(spy_analysis.calls) == 1
    assert collector_calls == ["demo"]
