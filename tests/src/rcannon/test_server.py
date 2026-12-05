"""Offline tests for the RCAnnon FastAPI server and shared service."""

import asyncio
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from rcannon.config import Settings
from rcannon.contracts import IncidentContext, RCAReport, Workflow
from rcannon.evidence import EvidenceReadError
from rcannon.server import create_app
from rcannon.service import (
    ConfigurationError,
    InvalidInputError,
    NamespaceDeniedError,
    RCAnnonService,
    UpstreamError,
)


def _settings(
    *,
    token: str | None = "test-secret-token",
    namespaces: tuple[str, ...] = ("demo",),
    api_key: str | None = "test-openai-key",
    kubeconfig: Path | None = Path("/tmp/fake-kubeconfig"),
    enable_local_mcp: bool = False,
) -> Settings:
    return Settings(
        openai_api_key=api_key,
        rca_kubeconfig_file=kubeconfig,
        allowed_namespaces=namespaces,
        rcannon_api_token=token,
        enable_local_mcp=enable_local_mcp,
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


class _StubAnalysisService:
    def __init__(
        self,
        *,
        result: str | RCAReport | None = None,
        error: Exception | None = None,
    ) -> None:
        self.calls: list[tuple[IncidentContext, Workflow | str | None]] = []
        self._result = result
        self._error = error
        self.closed = False

    async def analyze(
        self,
        context: IncidentContext,
        workflow: Workflow | str | None = None,
    ) -> str | RCAReport:
        self.calls.append((context, workflow))
        if self._error is not None:
            raise self._error
        if self._result is not None:
            return self._result
        if workflow == Workflow.BASE:
            return "Baseline free-text RCA."
        return _sample_report()

    async def close(self) -> None:
        self.closed = True


def _fake_collector_factory(
    *,
    snapshot: dict[str, list[dict[str, Any]]] | None = None,
    error: Exception | None = None,
    calls: list[str] | None = None,
):
    def _collect(
        *,
        namespace: str,
        criteria: Any,
        core_api: Any,
        custom_api: Any,
    ) -> dict[str, list[dict[str, Any]]]:
        if calls is not None:
            calls.append(namespace)
        if error is not None:
            raise error
        if snapshot is not None:
            return snapshot
        return {
            "manifests": [{"kind": "Pod", "name": "api-0"}],
            "events": [{"reason": "BackOff"}],
            "logs": [],
            "metrics": [],
            "checks": [],
        }

    return _collect


def _fake_k8s_factory(
    *,
    error: Exception | None = None,
):
    def _factory(rca_kubeconfig_file: Path | None) -> tuple[Any, Any, Any]:
        if error is not None:
            raise error
        return object(), object(), None

    return _factory


def _auth_headers(token: str = "test-secret-token") -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_health_and_auth_enforcement() -> None:
    app = create_app(_settings())
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 401
        assert client.get(
            "/api/health", headers=_auth_headers("wrong-token")
        ).status_code == 401
        assert client.get(
            "/api/health", headers={"Authorization": "Basic abc"}
        ).status_code == 401
        ok = client.get("/api/health", headers=_auth_headers())
        assert ok.status_code == 200
        assert ok.json() == {"status": "ok"}


def test_absent_configured_token_rejects_requests() -> None:
    app = create_app(_settings(token=None))
    with TestClient(app) as client:
        resp = client.get("/api/health", headers=_auth_headers())
        assert resp.status_code in (401, 503)
        assert "test-secret-token" not in resp.text


def test_docs_disabled_by_default() -> None:
    app = create_app(_settings())
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404
        assert client.get("/openapi.json").status_code == 404


def test_workflows_and_default_switching() -> None:
    service = RCAnnonService(
        _settings(),
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory(),
    )
    app = create_app(_settings(), service=service)
    with TestClient(app) as client:
        listed = client.get("/api/workflows", headers=_auth_headers())
        assert listed.status_code == 200
        assert listed.json()["workflows"] == ["base", "optimal", "mas"]

        default_resp = client.get(
            "/api/workflows/default", headers=_auth_headers()
        )
        assert default_resp.status_code == 200
        assert default_resp.json() == {"workflow": "optimal"}

        updated = client.put(
            "/api/workflows/default",
            headers=_auth_headers(),
            json={"workflow": "base"},
        )
        assert updated.status_code == 200
        assert updated.json() == {"workflow": "base"}

        analyzed = client.post(
            "/api/analyze",
            headers=_auth_headers(),
            json={"namespace": "demo", "incident": "Pod failing"},
        )
        assert analyzed.status_code == 200
        body = analyzed.json()
        assert body["workflow"] == "base"
        assert body["report"] == "Baseline free-text RCA."


def test_analyze_structured_report() -> None:
    stub = _StubAnalysisService()
    service = RCAnnonService(
        _settings(),
        analysis_service=stub,
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory(),
    )
    app = create_app(_settings(), service=service)
    with TestClient(app) as client:
        resp = client.post(
            "/api/analyze",
            headers=_auth_headers(),
            json={
                "namespace": "demo",
                "incident": "Pod crashing",
                "workflow": "mas",
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["workflow"] == "mas"
        assert data["report"]["cause"] == "Missing ConfigMap key"
        assert len(stub.calls) == 1
        assert stub.calls[0][0].resources == [{"kind": "Pod", "name": "api-0"}]


def test_deny_namespace_without_collector_call() -> None:
    calls: list[str] = []
    service = RCAnnonService(
        _settings(namespaces=("demo",)),
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(calls=calls),
        k8s_client_factory=_fake_k8s_factory(),
    )
    app = create_app(_settings(namespaces=("demo",)), service=service)
    with TestClient(app) as client:
        resp = client.post(
            "/api/analyze",
            headers=_auth_headers(),
            json={"namespace": "kube-system", "incident": "Pod failing"},
        )
        assert resp.status_code == 403
        assert calls == []

    with pytest.raises(NamespaceDeniedError):
        asyncio.run(service.collect_evidence("kube-system"))
    assert calls == []


def test_empty_allowed_namespaces_denies_all() -> None:
    calls: list[str] = []
    service = RCAnnonService(
        _settings(namespaces=()),
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(calls=calls),
        k8s_client_factory=_fake_k8s_factory(),
    )
    with pytest.raises(NamespaceDeniedError):
        asyncio.run(service.collect_evidence("demo"))
    assert calls == []


def test_invalid_input_and_raw_evidence_rejected_sanitized() -> None:
    app = create_app(_settings())
    with TestClient(app) as client:
        resp = client.post(
            "/api/analyze",
            headers=_auth_headers(),
            json={
                "namespace": "demo",
                "incident": "Pod failing",
                "resources": [{"secret": "super-secret-value"}],
            },
        )
        assert resp.status_code == 422
        assert "super-secret-value" not in resp.text


def test_missing_config_and_upstream_failures_sanitized() -> None:
    no_kube_service = RCAnnonService(
        _settings(kubeconfig=None),
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
    )
    with pytest.raises(ConfigurationError):
        asyncio.run(no_kube_service.collect_evidence("demo"))

    read_err_service = RCAnnonService(
        _settings(),
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(
            error=EvidenceReadError("Kubernetes pods: HTTP 500")
        ),
        k8s_client_factory=_fake_k8s_factory(),
    )
    app = create_app(_settings(), service=read_err_service)
    with TestClient(app) as client:
        resp = client.post(
            "/api/analyze",
            headers=_auth_headers(),
            json={"namespace": "demo", "incident": "Pod failing"},
        )
        assert resp.status_code == 502


def test_local_test_token_health_and_missing_kubeconfig_analyze() -> None:
    calls = {"collect": 0, "analyze": 0}

    def _counting_collector(**_kwargs: Any) -> dict[str, list[Any]]:
        calls["collect"] += 1
        return {}

    class _CountingAnalysis:
        async def analyze(self, *_args: Any, **_kwargs: Any) -> str:
            calls["analyze"] += 1
            return "should not run"

        async def close(self) -> None:
            return None

    settings = Settings(
        openai_api_key=None,
        rca_kubeconfig_file=None,
        allowed_namespaces=(),
        rcannon_api_token="rcannon-local-test",
    )
    service = RCAnnonService(
        settings,
        analysis_service=_CountingAnalysis(),
        collector=_counting_collector,
    )
    app = create_app(settings, service=service)
    headers = {"Authorization": "Bearer rcannon-local-test"}
    with TestClient(app) as client:
        health = client.get("/api/health", headers=headers)
        assert health.status_code == 200
        assert health.json() == {"status": "ok"}

        analyze = client.post(
            "/api/analyze",
            headers=headers,
            json={"namespace": "kube-system", "incident": "Pod failing"},
        )
        assert analyze.status_code == 503
        assert analyze.json() == {
            "detail": "RCA_KUBECONFIG_FILE is not configured."
        }
    assert calls == {"collect": 0, "analyze": 0}


def test_default_k8s_factory_uses_isolated_configuration(
    tmp_path: Path,
) -> None:
    from kubernetes import client as k8s_client
    from rcannon.service import _default_k8s_factory

    default_host = k8s_client.Configuration.get_default_copy().host
    kube_a = tmp_path / "kube_a.yaml"
    kube_b = tmp_path / "kube_b.yaml"
    template = (
        "apiVersion: v1\nkind: Config\n"
        "clusters:\n- name: c\n  cluster:\n    server: {server}\n"
        "users:\n- name: u\n  user:\n    token: tok\n"
        "contexts:\n- name: ctx\n  context:\n    cluster: c\n    user: u\n"
        "current-context: ctx\n"
    )
    kube_a.write_text(template.format(server="https://cluster-a:6443"))
    kube_b.write_text(template.format(server="https://cluster-b:6443"))

    _, _, client_a = _default_k8s_factory(kube_a)
    _, _, client_b = _default_k8s_factory(kube_b)
    try:
        assert client_a.configuration.host == "https://cluster-a:6443"
        assert client_b.configuration.host == "https://cluster-b:6443"
        assert k8s_client.Configuration.get_default_copy().host == default_host
    finally:
        client_a.close()
        client_b.close()


def test_collect_evidence_checks_criteria_and_closes_client_on_error() -> None:
    factory_calls = 0
    closed_clients: list[bool] = []

    class _FakeApiClient:
        def close(self) -> None:
            closed_clients.append(True)

    def _counting_factory(_kube: Path | None) -> tuple[Any, Any, Any]:
        nonlocal factory_calls
        factory_calls += 1
        return object(), object(), _FakeApiClient()

    service = RCAnnonService(
        _settings(),
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(
            error=EvidenceReadError("boom")
        ),
        k8s_client_factory=_counting_factory,
    )
    with pytest.raises(InvalidInputError):
        asyncio.run(service.collect_evidence("demo", criteria=["unknown"]))
    assert factory_calls == 0

    with pytest.raises(UpstreamError):
        asyncio.run(service.collect_evidence("demo", criteria=["events"]))
    assert factory_calls == 1
    assert closed_clients == [True]


def test_real_collector_redacts_canary_in_rest_analysis() -> None:
    from unittest.mock import Mock

    canary = "canary-secret-98765"
    core_api = Mock()
    core_api.api_client.sanitize_for_serialization.side_effect = (
        lambda obj: obj
    )
    core_api.list_namespaced_pod.return_value.items = [{
        "metadata": {"name": "web-1", "namespace": "demo"},
        "spec": {
            "containers": [{
                "name": "app",
                "env": [{"name": "API_TOKEN", "value": canary}],
            }]
        },
        "status": {"phase": "Running"},
    }]
    core_api.list_namespaced_event.return_value.items = []
    core_api.list_namespaced_service.return_value.items = []
    core_api.list_namespaced_endpoints.return_value.items = []
    core_api.list_namespaced_persistent_volume_claim.return_value.items = []
    core_api.list_namespaced_config_map.return_value.items = []
    core_api.list_namespaced_resource_quota.return_value.items = []
    core_api.list_namespaced_limit_range.return_value.items = []
    core_api.read_namespaced_pod_log.return_value = (
        f"Authorization: Bearer {canary}\n"
    )
    custom_api = Mock()
    custom_api.list_namespaced_custom_object.return_value = {"items": []}
    api_client = Mock()

    seen_contexts: list[Any] = []

    class _CapturingAnalysis(_StubAnalysisService):
        async def analyze(self, context: Any, *, workflow: Workflow) -> Any:
            seen_contexts.append(context)
            return await super().analyze(context, workflow=workflow)

    service = RCAnnonService(
        _settings(),
        analysis_service=_CapturingAnalysis(),
        k8s_client_factory=lambda _k: (core_api, custom_api, api_client),
    )
    app = create_app(_settings(), service=service)
    with TestClient(app) as client:
        resp = client.post(
            "/api/analyze",
            headers=_auth_headers(),
            json={"namespace": "demo", "incident": "Pod failing"},
        )
        assert resp.status_code == 200, resp.text
    assert len(seen_contexts) == 1
    dumped = seen_contexts[0].model_dump_json()
    assert canary not in dumped


def test_analyze_validates_incident_before_collection() -> None:
    from rcannon.workflows.openai_client import WorkflowError

    factory_calls = 0

    def _counting_factory(_kube: Path | None) -> tuple[Any, Any, Any]:
        nonlocal factory_calls
        factory_calls += 1
        return object(), object(), None

    service = RCAnnonService(
        _settings(api_key=None),
        analysis_service=None,
        collector=_fake_collector_factory(),
        k8s_client_factory=_counting_factory,
    )
    with pytest.raises(InvalidInputError):
        asyncio.run(service.analyze(namespace="demo", incident=""))
    assert factory_calls == 0

    bad_evidence_service = RCAnnonService(
        _settings(),
        analysis_service=_StubAnalysisService(),
        collector=lambda **_kw: {"manifests": "not-a-list"},
        k8s_client_factory=_fake_k8s_factory(),
    )
    with pytest.raises(UpstreamError):
        asyncio.run(
            bad_evidence_service.analyze(
                namespace="demo",
                incident="Pod failing",
            )
        )

    class _WorkflowErrAnalysis(_StubAnalysisService):
        async def analyze(self, context: Any, *, workflow: Workflow) -> Any:
            raise WorkflowError("provider down")

    wf_err_service = RCAnnonService(
        _settings(),
        analysis_service=_WorkflowErrAnalysis(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory(),
    )
    with pytest.raises(UpstreamError):
        asyncio.run(
            wf_err_service.analyze(namespace="demo", incident="Pod failing")
        )

    class _BuggyAnalysis(_StubAnalysisService):
        async def analyze(self, context: Any, *, workflow: Workflow) -> Any:
            raise TypeError("unexpected bug")

    buggy_service = RCAnnonService(
        _settings(),
        analysis_service=_BuggyAnalysis(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory(),
    )
    with pytest.raises(TypeError):
        asyncio.run(
            buggy_service.analyze(namespace="demo", incident="Pod failing")
        )


def test_bearer_auth_case_insensitive_scheme() -> None:
    service = RCAnnonService(
        _settings(),
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory(),
    )
    app = create_app(_settings(), service=service)
    with TestClient(app) as client:
        for scheme in ("bearer", "BEARER", "BeArEr"):
            resp = client.get(
                "/api/workflows",
                headers={"Authorization": f"{scheme} test-secret-token"},
            )
            assert resp.status_code == 200, resp.text
        bad = client.get(
            "/api/workflows",
            headers={"Authorization": "Basic test-secret-token"},
        )
        assert bad.status_code == 401
