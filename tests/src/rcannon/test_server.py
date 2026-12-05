"""Offline tests for the RCAnnon FastAPI server and shared service."""

import asyncio
import logging
from pathlib import Path
import subprocess
import sys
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


def test_logging_lifecycle_rest_outcomes_and_no_duplicate_access_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    service = RCAnnonService(
        _settings(),
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory(),
    )
    app = create_app(_settings(), service=service)
    with caplog.at_level(logging.INFO, logger="rcannon"):
        with TestClient(app) as client:
            start_msgs = [
                r.getMessage()
                for r in caplog.records
                if r.name == "rcannon.server"
            ]
            assert any(
                "RCAnnon service started" in msg
                and "default_workflow=optimal" in msg
                and "local_mcp_enabled=False" in msg
                and "allowed_namespaces=1" in msg
                and "kubeconfig_configured=True" in msg
                for msg in start_msgs
            )

            caplog.clear()
            assert client.get(
                "/api/health", headers=_auth_headers()
            ).is_success
            assert client.get(
                "/api/workflows", headers=_auth_headers()
            ).is_success
            assert client.get(
                "/api/workflows/default", headers=_auth_headers()
            ).is_success
            rcannon_routine = [
                r for r in caplog.records if r.name.startswith("rcannon")
            ]
            assert rcannon_routine == []

            caplog.clear()
            upd = client.put(
                "/api/workflows/default",
                headers=_auth_headers(),
                json={"workflow": "base"},
            )
            assert upd.status_code == 200
            assert any(
                r.name == "rcannon.server"
                and r.levelno == logging.INFO
                and "workflow=base" in r.getMessage()
                for r in caplog.records
            )

            caplog.clear()
            resp = client.post(
                "/api/analyze",
                headers=_auth_headers(),
                json={
                    "namespace": "demo",
                    "incident": "Pod failing",
                    "workflow": "optimal",
                },
            )
            assert resp.status_code == 200
            assert any(
                r.name == "rcannon.service"
                and r.levelno == logging.INFO
                and "Evidence collection completed" in r.getMessage()
                and "namespace=demo" in r.getMessage()
                and "criteria=5" in r.getMessage()
                and "records=2" in r.getMessage()
                and "duration_ms=" in r.getMessage()
                for r in caplog.records
            )
            assert any(
                r.name == "rcannon.server"
                and r.levelno == logging.INFO
                and "REST analyze completed" in r.getMessage()
                and "workflow=optimal" in r.getMessage()
                and "duration_ms=" in r.getMessage()
                for r in caplog.records
            )

            caplog.clear()
            assert client.get("/api/health").status_code == 401
            assert client.post(
                "/api/analyze",
                headers=_auth_headers(),
                json={
                    "namespace": "demo",
                    "incident": "Pod failing",
                    "extra": "nope",
                },
            ).status_code == 422
            assert client.post(
                "/api/analyze",
                headers=_auth_headers(),
                json={"namespace": "kube-system", "incident": "Pod failing"},
            ).status_code == 403
            assert client.post(
                "/api/analyze",
                headers=_auth_headers(),
                json={"namespace": "BAD_NS", "incident": "Pod failing"},
            ).status_code == 400

            err_msgs = [
                (r.levelno, r.getMessage())
                for r in caplog.records
                if r.name == "rcannon.server"
            ]
            assert any(
                lvl == logging.WARNING
                and "status=401" in msg
                and "reason=unauthorized" in msg
                for lvl, msg in err_msgs
            )
            assert any(
                lvl == logging.WARNING
                and "status=422" in msg
                and "reason=validation_failed" in msg
                for lvl, msg in err_msgs
            )
            assert any(
                lvl == logging.WARNING
                and "status=403" in msg
                and "reason=namespace_denied" in msg
                for lvl, msg in err_msgs
            )
            assert any(
                lvl == logging.WARNING
                and "status=400" in msg
                and "reason=invalid_input" in msg
                for lvl, msg in err_msgs
            )

        assert any(
            r.name == "rcannon.server"
            and r.levelno == logging.INFO
            and "RCAnnon service stopped" in r.getMessage()
            for r in caplog.records
        )


def test_logging_omits_sensitive_data_and_tracebacks(
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
) -> None:
    from rcannon.service import _default_k8s_factory
    from rcannon.workflows.openai_client import WorkflowError

    api_key = "sk-log-canary-openai"
    token = "tok-log-canary-bearer"
    bad_token = "tok-log-canary-wrong"
    incident = "incident-description-canary"
    evidence_canary = "evidence-pod-secret-canary"
    output_canary = "rca-output-report-canary"
    raw_err_canary = "raw-upstream-error-canary"
    kube_path = tmp_path / "canary-kubeconfig-path.yaml"
    kube_path.write_text("kubeconfig-body-canary: [invalid", encoding="utf-8")

    settings = _settings(
        token=token,
        api_key=api_key,
        kubeconfig=kube_path,
    )
    ok_service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(result=output_canary),
        collector=_fake_collector_factory(
            snapshot={
                "manifests": [{"kind": "Pod", "detail": evidence_canary}],
                "events": [],
                "logs": [],
                "metrics": [],
                "checks": [],
            }
        ),
        k8s_client_factory=_fake_k8s_factory(),
    )
    ok_app = create_app(settings, service=ok_service)

    class _FailingAnalysis(_StubAnalysisService):
        async def analyze(self, context: Any, *, workflow: Workflow) -> Any:
            raise WorkflowError(raw_err_canary)

    err_service = RCAnnonService(
        settings,
        analysis_service=_FailingAnalysis(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory(),
    )
    err_app = create_app(settings, service=err_service)

    no_kube_service = RCAnnonService(
        _settings(token=token, api_key=api_key, kubeconfig=None),
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
    )
    no_kube_app = create_app(
        _settings(token=token, api_key=api_key, kubeconfig=None),
        service=no_kube_service,
    )

    with caplog.at_level(logging.INFO, logger="rcannon"):
        with TestClient(ok_app) as client:
            assert client.get(
                "/api/health", headers=_auth_headers(bad_token)
            ).status_code == 401
            resp = client.post(
                "/api/analyze",
                headers=_auth_headers(token),
                json={
                    "namespace": "demo",
                    "incident": incident,
                    "workflow": "base",
                },
            )
            assert resp.status_code == 200

        with TestClient(err_app) as client:
            resp = client.post(
                "/api/analyze",
                headers=_auth_headers(token),
                json={"namespace": "demo", "incident": incident},
            )
            assert resp.status_code == 502

        with TestClient(no_kube_app) as client:
            resp = client.post(
                "/api/analyze",
                headers=_auth_headers(token),
                json={"namespace": "demo", "incident": incident},
            )
            assert resp.status_code == 503

        with pytest.raises(ConfigurationError):
            _default_k8s_factory(kube_path)

    rcannon_records = [
        r for r in caplog.records if r.name.startswith("rcannon")
    ]
    assert rcannon_records
    for record in rcannon_records:
        assert record.exc_info is None
        assert record.exc_text is None
    joined = "\n".join(r.getMessage() for r in rcannon_records)
    assert "status=502" in joined
    assert "status=503" in joined
    assert "kubeconfig_load_failed" in joined
    for forbidden in (
        api_key,
        token,
        bad_token,
        "canary-kubeconfig-path",
        "kubeconfig-body-canary",
        incident,
        evidence_canary,
        output_canary,
        raw_err_canary,
        "Traceback",
    ):
        assert forbidden not in joined


def test_uvicorn_default_logging_shows_rcannon_info_without_duplicates(
) -> None:
    script = (
        "import logging\n"
        "import uvicorn.config\n"
        "from fastapi.testclient import TestClient\n"
        "from rcannon.config import Settings\n"
        "from rcannon.server import create_app\n"
        "cfg = uvicorn.config.Config(\n"
        "    'rcannon.server:create_app', factory=True\n"
        ")\n"
        "cfg.configure_logging()\n"
        "settings = Settings(rcannon_api_token='tok-test')\n"
        "_ = create_app(settings)\n"
        "app = create_app(settings)\n"
        "access_logger = logging.getLogger('uvicorn.access')\n"
        "assert len(access_logger.handlers) == 1\n"
        "assert access_logger.propagate is False\n"
        "assert len(logging.getLogger('rcannon').handlers) == 1\n"
        "assert logging.getLogger().handlers == []\n"
        "with TestClient(app) as client:\n"
        "    headers = {'Authorization': 'Bearer tok-test'}\n"
        "    assert client.get('/api/health', headers=headers).is_success\n"
        "    resp = client.put(\n"
        "        '/api/workflows/default',\n"
        "        headers=headers,\n"
        "        json={'workflow': 'base'},\n"
        "    )\n"
        "    assert resp.status_code == 200\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr.count("RCAnnon service started") == 1, result.stderr
    assert result.stderr.count("RCAnnon service stopped") == 1, result.stderr
    assert result.stderr.count(
        "REST default workflow updated workflow=base"
    ) == 1, result.stderr
    assert "tok-test" not in result.stderr
    assert "/api/health" not in result.stderr
