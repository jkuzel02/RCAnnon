"""Offline tests for the RCAnnon FastAPI server and shared service."""

import asyncio
from datetime import datetime, timezone
from importlib import resources
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import time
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
    restrict_namespaces: bool | None = None,
    api_key: str | None = "test-openai-key",
    kubeconfig: Path | None = Path("/tmp/fake-kubeconfig"),
    enable_local_mcp: bool = False,
) -> Settings:
    return Settings(
        openai_api_key=api_key,
        rcannon_kubeconfig_file=kubeconfig,
        allowed_namespaces=namespaces,
        restrict_namespaces=(
            bool(namespaces)
            if restrict_namespaces is None
            else restrict_namespaces
        ),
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
        if workflow == Workflow.QUICK:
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
    def _factory(
        rcannon_kubeconfig_file: Path | None,
    ) -> tuple[Any, Any, Any]:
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
        assert listed.json()["workflows"] == ["quick", "balanced", "deep"]

        default_resp = client.get(
            "/api/workflows/default", headers=_auth_headers()
        )
        assert default_resp.status_code == 200
        assert default_resp.json() == {"workflow": "balanced"}

        updated = client.put(
            "/api/workflows/default",
            headers=_auth_headers(),
            json={"workflow": "quick"},
        )
        assert updated.status_code == 200
        assert updated.json() == {"workflow": "quick"}

        analyzed = client.post(
            "/api/analyze",
            headers=_auth_headers(),
            json={"namespace": "demo", "incident": "Pod failing"},
        )
        assert analyzed.status_code == 200
        body = analyzed.json()
        assert body["workflow"] == "quick"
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
                "workflow": "deep",
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["workflow"] == "deep"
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


def test_empty_allowed_namespaces_allows_cluster_access() -> None:
    calls: list[str] = []
    service = RCAnnonService(
        _settings(namespaces=()),
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(calls=calls),
        k8s_client_factory=_fake_k8s_factory(),
    )
    snapshot = asyncio.run(service.collect_evidence("demo"))
    assert calls == ["demo"]
    assert "manifests" in snapshot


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
        rcannon_kubeconfig_file=None,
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
            "detail": "RCANNON_KUBECONFIG_FILE is not configured."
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
                and "default_workflow=balanced" in msg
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
                json={"workflow": "quick"},
            )
            assert upd.status_code == 200
            assert any(
                r.name == "rcannon.server"
                and r.levelno == logging.INFO
                and "workflow=quick" in r.getMessage()
                for r in caplog.records
            )

            caplog.clear()
            resp = client.post(
                "/api/analyze",
                headers=_auth_headers(),
                json={
                    "namespace": "demo",
                    "incident": "Pod failing",
                    "workflow": "balanced",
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
                and "workflow=balanced" in r.getMessage()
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
                    "workflow": "quick",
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
        "        json={'workflow': 'quick'},\n"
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
    utc_ts = re.compile(
        r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z INFO rcannon\.server: "
    )
    started_lines = [
        line for line in result.stderr.splitlines()
        if "RCAnnon service started" in line
    ]
    stopped_lines = [
        line for line in result.stderr.splitlines()
        if "RCAnnon service stopped" in line
    ]
    updated_lines = [
        line for line in result.stderr.splitlines()
        if "REST default workflow updated workflow=quick" in line
    ]
    assert len(started_lines) == 1, result.stderr
    assert len(stopped_lines) == 1, result.stderr
    assert len(updated_lines) == 1, result.stderr
    for line in started_lines + stopped_lines + updated_lines:
        assert utc_ts.match(line), line
    assert "tok-test" not in result.stderr
    assert "/api/health" not in result.stderr


def test_utc_formatters_emit_iso8601_utc_z_regardless_of_timezone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from rcannon.logging_config import (
        RCANNON_LOG_FORMAT,
        UTCAccessFormatter,
        UTCDefaultFormatter,
        UTCFormatter,
    )

    monkeypatch.setenv("TZ", "EST+5")
    if hasattr(time, "tzset"):
        time.tzset()
    try:
        assert logging.Formatter.converter is time.localtime

        def _record(
            name: str,
            msg: str,
            args: tuple[Any, ...] = (),
        ) -> logging.LogRecord:
            rec = logging.LogRecord(
                name=name,
                level=logging.INFO,
                pathname=__file__,
                lineno=1,
                msg=msg,
                args=args,
                exc_info=None,
            )
            rec.created = 1700000000.05
            rec.msecs = 50.0
            return rec

        rcannon_fmt = UTCFormatter(RCANNON_LOG_FORMAT)
        rcannon_line = rcannon_fmt.format(
            _record("rcannon.server", "RCAnnon service started")
        )
        assert rcannon_line == (
            "2023-11-14T22:13:20.050Z INFO rcannon.server: "
            "RCAnnon service started"
        )

        custom_date_fmt = UTCFormatter(
            RCANNON_LOG_FORMAT, datefmt="%Y-%m-%dT%H:%M:%SZ"
        )
        assert custom_date_fmt.format(
            _record("rcannon.server", "ping")
        ) == "2023-11-14T22:13:20Z INFO rcannon.server: ping"

        default_fmt = UTCDefaultFormatter(
            "%(asctime)s %(levelprefix)s %(message)s", use_colors=False
        )
        default_line = default_fmt.format(
            _record("uvicorn.error", "Application startup complete.")
        )
        assert default_line == (
            "2023-11-14T22:13:20.050Z INFO:     Application startup complete."
        )

        access_fmt = UTCAccessFormatter(
            '%(asctime)s %(levelprefix)s %(client_addr)s - '
            '"%(request_line)s" %(status_code)s',
            use_colors=False,
        )
        access_line = access_fmt.format(
            _record(
                "uvicorn.access",
                '%s - "%s %s HTTP/%s" %d',
                ("127.0.0.1:54321", "GET", "/api/health", "1.1", 200),
            )
        )
        assert access_line == (
            "2023-11-14T22:13:20.050Z INFO:     "
            '127.0.0.1:54321 - "GET /api/health HTTP/1.1" 200 OK'
        )
    finally:
        monkeypatch.delenv("TZ", raising=False)
        if hasattr(time, "tzset"):
            time.tzset()


def test_packaged_logging_json_formats_uvicorn_and_rcannon_utc_no_dups(
) -> None:
    resource = resources.files("rcannon").joinpath("logging.json")
    assert resource.is_file()
    parsed = json.loads(resource.read_text(encoding="utf-8"))
    assert parsed["version"] == 1
    assert parsed["disable_existing_loggers"] is False

    script = (
        "from importlib import resources\n"
        "import logging\n"
        "import uvicorn.config\n"
        "from fastapi.testclient import TestClient\n"
        "from rcannon.config import Settings\n"
        "from rcannon.server import create_app\n"
        "with resources.as_file(\n"
        "    resources.files('rcannon').joinpath('logging.json')\n"
        ") as cfg_path:\n"
        "    cfg = uvicorn.config.Config(\n"
        "        'rcannon.server:create_app',\n"
        "        factory=True,\n"
        "        log_config=str(cfg_path),\n"
        "    )\n"
        "    cfg.configure_logging()\n"
        "settings = Settings(rcannon_api_token='tok-log-secret')\n"
        "_ = create_app(settings)\n"
        "app = create_app(settings)\n"
        "assert len(logging.getLogger('uvicorn').handlers) == 1\n"
        "assert len(logging.getLogger('uvicorn.access').handlers) == 1\n"
        "assert len(logging.getLogger('rcannon').handlers) == 1\n"
        "assert logging.getLogger('rcannon').propagate is False\n"
        "assert logging.getLogger().handlers == []\n"
        "logging.getLogger('uvicorn.error').info(\n"
        "    'Application startup complete.'\n"
        ")\n"
        "logging.getLogger('uvicorn.access').info(\n"
        "    '%s - \"%s %s HTTP/%s\" %d',\n"
        "    '127.0.0.1:54321',\n"
        "    'GET',\n"
        "    '/api/health',\n"
        "    '1.1',\n"
        "    200,\n"
        ")\n"
        "with TestClient(app) as client:\n"
        "    headers = {'Authorization': 'Bearer tok-log-secret'}\n"
        "    assert client.get('/api/health', headers=headers).is_success\n"
    )
    env = os.environ.copy()
    env["TZ"] = "EST+5"
    before = datetime.now(timezone.utc)
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    after = datetime.now(timezone.utc)
    assert result.returncode == 0, result.stderr

    ts_prefix = re.compile(
        r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z) (.+)$"
    )
    stderr_lines = [
        line for line in result.stderr.splitlines() if line.strip()
    ]
    stdout_lines = [
        line for line in result.stdout.splitlines() if line.strip()
    ]
    assert stderr_lines, result.stderr
    assert stdout_lines, result.stdout

    for line in stderr_lines + stdout_lines:
        match = ts_prefix.match(line)
        assert match is not None, f"Missing UTC ISO 8601 Z timestamp: {line!r}"
        ts = datetime.fromisoformat(match.group(1))
        assert ts.tzinfo == timezone.utc
        assert (
            before.timestamp() - 5 <= ts.timestamp() <= after.timestamp() + 5
        )

    assert result.stderr.count("Application startup complete.") == 1
    assert result.stderr.count("RCAnnon service started") == 1
    assert result.stderr.count("RCAnnon service stopped") == 1
    assert any(
        'GET /api/health HTTP/1.1" 200 OK' in line for line in stdout_lines
    ), result.stdout
    assert "tok-log-secret" not in result.stderr
    assert "tok-log-secret" not in result.stdout


def test_uvicorn_cli_resolves_uvicorn_log_config_env_var(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib

    from click.testing import CliRunner
    import uvicorn.config

    uvicorn_main = importlib.import_module("uvicorn.main")
    captured: dict[str, Any] = {}

    def _fake_run(app: Any, **kwargs: Any) -> None:
        captured["app"] = app
        captured.update(kwargs)

    monkeypatch.setattr(uvicorn_main, "run", _fake_run)
    cli_args = [
        "rcannon.server:create_app",
        "--factory",
        "--host",
        "127.0.0.1",
        "--port",
        "8000",
        "--no-proxy-headers",
    ]

    with resources.as_file(
        resources.files("rcannon").joinpath("logging.json")
    ) as cfg_path:
        result = CliRunner().invoke(
            uvicorn_main.main,
            cli_args,
            env={"UVICORN_LOG_CONFIG": str(cfg_path)},
        )
        assert result.exit_code == 0, result.output
        assert captured["app"] == "rcannon.server:create_app"
        assert captured["factory"] is True
        assert captured["log_config"] == str(cfg_path)

    captured.clear()
    fallback_result = CliRunner().invoke(
        uvicorn_main.main,
        cli_args,
        env={},
    )
    assert fallback_result.exit_code == 0, fallback_result.output
    assert captured["log_config"] == uvicorn.config.LOGGING_CONFIG


def test_create_app_preserves_developer_custom_logging() -> None:
    env = os.environ.copy()
    env["TZ"] = "EST+5"

    # Case 1: Custom root logging configured before create_app.
    root_script = (
        "import logging\n"
        "from fastapi.testclient import TestClient\n"
        "from rcannon.config import Settings\n"
        "from rcannon.server import create_app\n"
        "logging.basicConfig(\n"
        "    level=logging.INFO,\n"
        "    format='CUSTOM-ROOT %(levelname)s %(name)s %(message)s',\n"
        ")\n"
        "app = create_app(Settings(rcannon_api_token='tok-custom-root'))\n"
        "assert logging.getLogger('rcannon').handlers == []\n"
        "with TestClient(app) as client:\n"
        "    assert client.get(\n"
        "        '/api/health',\n"
        "        headers={'Authorization': 'Bearer tok-custom-root'},\n"
        "    ).is_success\n"
    )
    root_res = subprocess.run(
        [sys.executable, "-c", root_script],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert root_res.returncode == 0, root_res.stderr
    assert root_res.stderr.count(
        "CUSTOM-ROOT INFO rcannon.server RCAnnon service started"
    ) == 1, root_res.stderr
    assert "tok-custom-root" not in root_res.stderr

    # Case 2: Custom rcannon logger handler and WARNING level preserved.
    pkg_script = (
        "import logging\n"
        "from fastapi.testclient import TestClient\n"
        "from rcannon.config import Settings\n"
        "from rcannon.server import create_app\n"
        "pkg = logging.getLogger('rcannon')\n"
        "pkg.setLevel(logging.WARNING)\n"
        "pkg.propagate = False\n"
        "handler = logging.StreamHandler()\n"
        "handler.setFormatter(\n"
        "    logging.Formatter('CUSTOM-PKG %(levelname)s %(message)s')\n"
        ")\n"
        "pkg.addHandler(handler)\n"
        "app = create_app(Settings(rcannon_api_token='tok-custom-pkg'))\n"
        "assert pkg.level == logging.WARNING\n"
        "assert len(pkg.handlers) == 1\n"
        "with TestClient(app) as client:\n"
        "    assert client.get('/api/health').status_code == 401\n"
    )
    pkg_res = subprocess.run(
        [sys.executable, "-c", pkg_script],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert pkg_res.returncode == 0, pkg_res.stderr
    assert "RCAnnon service started" not in pkg_res.stderr
    assert pkg_res.stderr.count(
        "CUSTOM-PKG WARNING REST request failed path=/api/health "
        "status=401 reason=unauthorized"
    ) == 1, pkg_res.stderr
    assert "tok-custom-pkg" not in pkg_res.stderr


def test_logging_startup_and_shutdown_failures_sanitized(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_canary = "startup-secret-canary-555"
    monkeypatch.setenv("RCANNON_API_TOKEN", f"bad token {secret_canary}")

    with caplog.at_level(logging.INFO, logger="rcannon"):
        with pytest.raises(ValueError, match="RCANNON_API_TOKEN"):
            create_app()

    records = [r for r in caplog.records if r.name == "rcannon.server"]
    assert any(
        r.levelno == logging.ERROR
        and (
            "RCAnnon service startup failed stage=settings "
            "error_type=ValueError"
        ) in r.getMessage()
        for r in records
    )
    assert secret_canary not in "\n".join(r.getMessage() for r in records)

    # Shutdown failure when closing owned client is logged safely.
    caplog.clear()
    close_canary = "shutdown-secret-canary-555"

    async def _boom_close(self: RCAnnonService) -> None:
        raise RuntimeError(close_canary)

    monkeypatch.setattr(RCAnnonService, "close", _boom_close)
    app_owned = create_app(_settings())

    async def _enter_and_exit() -> None:
        async with app_owned.router.lifespan_context(app_owned):
            pass

    with caplog.at_level(logging.INFO, logger="rcannon"):
        with pytest.raises(RuntimeError):
            asyncio.run(_enter_and_exit())

    shutdown_records = [
        r for r in caplog.records if r.name == "rcannon.server"
    ]
    for record in shutdown_records:
        assert record.exc_info is None
        assert record.exc_text is None
    joined = "\n".join(r.getMessage() for r in shutdown_records)
    assert "api_token_configured=True" in joined
    assert "openai_api_key_configured=True" in joined
    assert (
        "RCAnnon service shutdown failed stage=service_close "
        "error_type=RuntimeError"
    ) in joined
    assert close_canary not in joined

    # Startup lifespan failure is logged safely without leaking text.
    caplog.clear()
    lifespan_canary = "lifespan-start-secret-canary-555"

    class _FailingMcpApp:
        def lifespan(self, _app: Any):
            from contextlib import asynccontextmanager

            @asynccontextmanager
            async def _cm():
                raise RuntimeError(lifespan_canary)
                yield

            return _cm()

    class _FailingMcp:
        def http_app(self, **_kwargs: Any) -> Any:
            return _FailingMcpApp()

    monkeypatch.setattr(
        "rcannon.server._build_mcp", lambda _svc: _FailingMcp()
    )
    failing_mcp_app = create_app(_settings(enable_local_mcp=True))

    async def _enter_failing() -> None:
        async with failing_mcp_app.router.lifespan_context(failing_mcp_app):
            pass

    with caplog.at_level(logging.INFO, logger="rcannon"):
        with pytest.raises(RuntimeError):
            asyncio.run(_enter_failing())

    lifespan_records = [
        r for r in caplog.records if r.name == "rcannon.server"
    ]
    for record in lifespan_records:
        assert record.exc_info is None
        assert record.exc_text is None
    lifespan_joined = "\n".join(r.getMessage() for r in lifespan_records)
    assert (
        "RCAnnon service startup failed stage=lifespan "
        "error_type=RuntimeError"
    ) in lifespan_joined
    assert lifespan_canary not in lifespan_joined


def test_logging_rest_analyze_start_and_unexpected_500_sanitized(
    caplog: pytest.LogCaptureFixture,
) -> None:
    crash_canary = "rest-crash-secret-canary-888"

    class _ExplodingAnalysis(_StubAnalysisService):
        async def analyze(
            self,
            context: IncidentContext,
            workflow: Workflow | str | None = None,
        ) -> str | RCAReport:
            raise RuntimeError(crash_canary)

    settings = _settings()
    ok_service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory(),
    )
    ok_app = create_app(settings, service=ok_service)

    boom_service = RCAnnonService(
        settings,
        analysis_service=_ExplodingAnalysis(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory(),
    )
    boom_app = create_app(settings, service=boom_service)

    no_tok_app = create_app(_settings(token=None))

    with caplog.at_level(logging.INFO, logger="rcannon"):
        with TestClient(ok_app) as client:
            resp = client.post(
                "/api/analyze",
                headers=_auth_headers(),
                json={"namespace": "demo", "incident": "Pod failing"},
            )
            assert resp.status_code == 200

        with TestClient(boom_app, raise_server_exceptions=False) as client:
            resp = client.post(
                "/api/analyze",
                headers=_auth_headers(),
                json={"namespace": "demo", "incident": "Pod failing"},
            )
            assert resp.status_code == 500
            assert resp.json() == {"detail": "Internal server error."}
            assert crash_canary not in resp.text

        with TestClient(no_tok_app) as client:
            assert (
                client.get("/api/health", headers=_auth_headers()).status_code
                == 503
            )

    rcannon_records = [
        r for r in caplog.records if r.name.startswith("rcannon")
    ]
    for record in rcannon_records:
        assert record.exc_info is None
        assert record.exc_text is None
    joined = "\n".join(r.getMessage() for r in rcannon_records)

    assert "REST analyze started workflow=balanced" in joined
    assert "Evidence collection started namespace=demo criteria=5" in joined
    assert (
        "REST request failed path=/api/analyze status=500 "
        "reason=unexpected_error error_type=RuntimeError"
    ) in joined
    assert "Configuration check failed reason=api_token_not_configured" in (
        joined
    )
    assert crash_canary not in joined


def test_unexpected_errors_consumed_at_asgi_boundary_without_escape(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    rest_canary = "asgi-rest-secret-canary-901"
    ui_index_canary = "asgi-ui-index-secret-canary-902"
    ui_analyze_canary = "asgi-ui-analyze-secret-canary-903"
    mcp_canary = "asgi-mcp-secret-canary-904"

    class _ExplodingAnalysis(_StubAnalysisService):
        async def analyze(
            self,
            context: IncidentContext,
            workflow: Workflow | str | None = None,
        ) -> str | RCAReport:
            raise RuntimeError(rest_canary)

    settings = _settings()
    rest_service = RCAnnonService(
        settings,
        analysis_service=_ExplodingAnalysis(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory(),
    )
    rest_app = create_app(settings, service=rest_service)

    async def _call_asgi(
        app: Any,
        *,
        method: str,
        path: str,
        headers: list[tuple[bytes, bytes]],
        body: bytes = b"",
    ) -> tuple[int, dict[bytes, bytes], bytes]:
        sent_body = False
        status_code = 0
        resp_headers: dict[bytes, bytes] = {}
        chunks: list[bytes] = []

        async def _receive() -> dict[str, Any]:
            nonlocal sent_body
            if not sent_body:
                sent_body = True
                return {
                    "type": "http.request",
                    "body": body,
                    "more_body": False,
                }
            return {"type": "http.disconnect"}

        async def _send(message: dict[str, Any]) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                for k, v in message.get("headers", ()):
                    resp_headers[k.lower()] = v
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": b"",
            "headers": headers,
            "client": ("127.0.0.1", 12345),
            "server": ("127.0.0.1", 8000),
        }
        await app(scope, _receive, _send)
        return status_code, resp_headers, b"".join(chunks)

    with caplog.at_level(logging.INFO, logger="rcannon"):
        # Direct ASGI call must consume the error rather than reraising.
        status, _, body_bytes = asyncio.run(
            _call_asgi(
                rest_app,
                method="POST",
                path="/api/analyze",
                headers=[
                    (b"host", b"127.0.0.1:8000"),
                    (b"authorization", b"Bearer test-secret-token"),
                    (b"content-type", b"application/json"),
                ],
                body=b'{"namespace":"demo","incident":"Pod failing"}',
            )
        )
        assert status == 500
        assert json.loads(body_bytes) == {"detail": "Internal server error."}
        assert rest_canary not in body_bytes.decode("utf-8")

        # Default TestClient (raise_server_exceptions=True) succeeds
        # with the sanitized 500 response instead of raising raw error.
        with TestClient(rest_app) as client:
            resp = client.post(
                "/api/analyze",
                headers=_auth_headers(),
                json={"namespace": "demo", "incident": "Pod failing"},
            )
            assert resp.status_code == 500
            assert resp.json() == {"detail": "Internal server error."}
            assert rest_canary not in resp.text

        # UI GET / unexpected error is consumed at ASGI boundary.
        def _boom_render(**_kwargs: Any) -> str:
            raise RuntimeError(ui_index_canary)

        monkeypatch.setattr("rcannon.server.render_ui_page", _boom_render)
        ui_index_app = create_app(settings)
        status, resp_headers, body_bytes = asyncio.run(
            _call_asgi(
                ui_index_app,
                method="GET",
                path="/",
                headers=[(b"host", b"127.0.0.1:8000")],
            )
        )
        assert status == 500
        assert json.loads(body_bytes) == {"detail": "Internal server error."}
        assert resp_headers.get(b"cache-control") == b"no-store"
        assert resp_headers.get(b"x-content-type-options") == b"nosniff"
        assert ui_index_canary not in body_bytes.decode("utf-8")

        # UI POST /ui/analyze direct handler crash is consumed cleanly.
        class _BrokenWorkflowService(RCAnnonService):
            def get_default_workflow(self) -> Workflow:
                raise RuntimeError(ui_analyze_canary)

        ui_boom_service = _BrokenWorkflowService(
            settings,
            analysis_service=_StubAnalysisService(),
            collector=_fake_collector_factory(),
            k8s_client_factory=_fake_k8s_factory(),
        )
        ui_boom_app = create_app(settings, service=ui_boom_service)
        status, resp_headers, body_bytes = asyncio.run(
            _call_asgi(
                ui_boom_app,
                method="POST",
                path="/ui/analyze",
                headers=[
                    (b"host", b"127.0.0.1:8000"),
                    (b"origin", b"http://127.0.0.1:8000"),
                    (b"sec-fetch-site", b"same-origin"),
                    (b"content-type", b"application/json"),
                ],
                body=b'{"namespace":"demo","incident":"Pod failing"}',
            )
        )
        assert status == 500
        assert json.loads(body_bytes) == {"detail": "Internal server error."}
        assert resp_headers.get(b"cache-control") == b"no-store"
        assert resp_headers.get(b"x-content-type-options") == b"nosniff"
        assert ui_analyze_canary not in body_bytes.decode("utf-8")

        # Local MCP unexpected crash is consumed without escaping ASGI.
        class _BoomMcpApp:
            async def __call__(
                self, scope: Any, receive: Any, send: Any
            ) -> None:
                raise RuntimeError(mcp_canary)

        class _BoomMcp:
            def http_app(self, **_kwargs: Any) -> Any:
                return _BoomMcpApp()

        monkeypatch.setattr(
            "rcannon.server._build_mcp", lambda _svc: _BoomMcp()
        )
        mcp_boom_app = create_app(_settings(enable_local_mcp=True))
        status, _, body_bytes = asyncio.run(
            _call_asgi(
                mcp_boom_app,
                method="POST",
                path="/mcp",
                headers=[(b"host", b"127.0.0.1:8000")],
            )
        )
        assert status == 500
        assert json.loads(body_bytes) == {"detail": "Internal server error."}
        assert mcp_canary not in body_bytes.decode("utf-8")

    records = [r for r in caplog.records if r.name.startswith("rcannon")]
    for record in records:
        assert record.exc_info is None
        assert record.exc_text is None
    joined = "\n".join(r.getMessage() for r in records)
    for canary in (
        rest_canary,
        ui_index_canary,
        ui_analyze_canary,
        mcp_canary,
    ):
        assert canary not in joined
    assert (
        "REST request failed path=/api/analyze status=500 "
        "reason=unexpected_error error_type=RuntimeError"
    ) in joined
    assert (
        "Web UI request failed path=/ status=500 "
        "reason=unexpected_error error_type=RuntimeError duration_ms="
    ) in joined
    assert (
        "Web UI request failed path=/ui/analyze status=500 "
        "reason=unexpected_error error_type=RuntimeError duration_ms="
    ) in joined
    assert (
        "Local MCP request failed reason=unexpected_error "
        "error_type=RuntimeError"
    ) in joined
    assert "REST request failed path=/mcp" not in joined


def test_lifecycle_exceptions_do_not_leak_raw_errors_to_uvicorn(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextlib import asynccontextmanager
    import traceback

    # 1. Unexpected non-ValueError in stage=settings is sanitized, while
    # safe Settings ValueError messages remain intact.
    bad_val_canary = "settings-value-secret-canary"
    monkeypatch.setenv("RCANNON_API_TOKEN", f"invalid {bad_val_canary}")
    with pytest.raises(ValueError, match="RCANNON_API_TOKEN") as val_exc:
        create_app()
    assert bad_val_canary not in str(val_exc.value)

    settings_canary = "settings-unexpected-secret-canary"
    monkeypatch.setattr(
        Settings,
        "from_env",
        classmethod(
            lambda cls: (_ for _ in ()).throw(RuntimeError(settings_canary))
        ),
    )
    with caplog.at_level(logging.INFO, logger="rcannon"):
        with pytest.raises(RuntimeError) as settings_exc:
            create_app()
        tb_text = "".join(
            traceback.format_exception(settings_exc.value)
        )
    assert settings_canary not in str(settings_exc.value)
    assert settings_canary not in tb_text

    # 2. Initialization failure is sanitized without leaking raw error.
    caplog.clear()
    init_canary = "init-secret-canary"

    def _boom_mcp(_svc: Any) -> Any:
        raise RuntimeError(init_canary)

    monkeypatch.setattr("rcannon.server._build_mcp", _boom_mcp)
    with caplog.at_level(logging.INFO, logger="rcannon"):
        with pytest.raises(RuntimeError) as init_exc:
            create_app(_settings(enable_local_mcp=True))
        init_tb = "".join(traceback.format_exception(init_exc.value))
    assert init_canary not in str(init_exc.value)
    assert init_canary not in init_tb
    assert any(
        "RCAnnon service startup failed stage=initialization "
        "error_type=RuntimeError" in r.getMessage()
        for r in caplog.records
        if r.name == "rcannon.server"
    )

    # 3. Lifespan startup failure sends sanitized ASGI failure message.
    caplog.clear()
    lifespan_start_canary = "lifespan-startup-raw-secret-canary"

    class _FailStartMcpApp:
        def lifespan(self, _app: Any):
            @asynccontextmanager
            async def _cm():
                raise RuntimeError(lifespan_start_canary)
                yield

            return _cm()

    class _FailStartMcp:
        def http_app(self, **_kwargs: Any) -> Any:
            return _FailStartMcpApp()

    monkeypatch.setattr(
        "rcannon.server._build_mcp", lambda _svc: _FailStartMcp()
    )
    start_fail_app = create_app(_settings(enable_local_mcp=True))
    start_events: list[dict[str, Any]] = []

    async def _run_start_fail() -> None:
        async def _receive() -> dict[str, Any]:
            return {"type": "lifespan.startup"}

        async def _send(msg: dict[str, Any]) -> None:
            start_events.append(msg)

        await start_fail_app(
            {"type": "lifespan", "asgi": {"version": "3.0"}, "state": {}},
            _receive,
            _send,
        )

    with pytest.raises(RuntimeError) as start_exc:
        asyncio.run(_run_start_fail())
    start_tb = "".join(traceback.format_exception(start_exc.value))
    assert any(
        e.get("type") == "lifespan.startup.failed" for e in start_events
    )
    assert lifespan_start_canary not in str(start_exc.value)
    assert lifespan_start_canary not in start_tb
    for event in start_events:
        assert lifespan_start_canary not in str(event.get("message", ""))

    # 4. Lifespan shutdown failure (service_close & stack) sanitized.
    close_canary = "lifespan-close-raw-secret-canary"
    mcp_close_canary = "lifespan-mcp-close-raw-secret-canary"

    class _FailExitMcpApp:
        def lifespan(self, _app: Any):
            @asynccontextmanager
            async def _cm():
                try:
                    yield
                finally:
                    raise RuntimeError(mcp_close_canary)

            return _cm()

    class _FailExitMcp:
        def http_app(self, **_kwargs: Any) -> Any:
            return _FailExitMcpApp()

    async def _boom_close(self: RCAnnonService) -> None:
        raise RuntimeError(close_canary)

    monkeypatch.setattr(RCAnnonService, "close", _boom_close)
    monkeypatch.setattr(
        "rcannon.server._build_mcp", lambda _svc: _FailExitMcp()
    )
    close_fail_app = create_app(_settings(enable_local_mcp=True))
    close_events: list[dict[str, Any]] = []

    async def _run_close_fail() -> None:
        nonlocal close_events
        incoming = iter(
            [
                {"type": "lifespan.startup"},
                {"type": "lifespan.shutdown"},
            ]
        )

        async def _receive() -> dict[str, Any]:
            return next(incoming)

        async def _send(msg: dict[str, Any]) -> None:
            close_events.append(msg)

        await close_fail_app(
            {"type": "lifespan", "asgi": {"version": "3.0"}, "state": {}},
            _receive,
            _send,
        )

    with pytest.raises(RuntimeError) as close_exc:
        asyncio.run(_run_close_fail())
    close_tb = "".join(traceback.format_exception(close_exc.value))
    assert any(
        e.get("type") == "lifespan.shutdown.failed" for e in close_events
    )
    for secret in (close_canary, mcp_close_canary):
        assert secret not in str(close_exc.value)
        assert secret not in close_tb
        for event in close_events:
            assert secret not in str(event.get("message", ""))


def test_rest_analyze_model_selection_error_vs_generic_upstream_502(
    caplog: pytest.LogCaptureFixture,
) -> None:
    import httpx

    from rcannon.workflows import AnalysisService

    api_key = "sk-rest-model-secret-canary"
    token = "tok-rest-model-bearer-canary"
    raw_canary = "raw-einfra-provider-canary"
    bad_model = "oss-gpt-120b"

    def bad_model_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": (
                        f"Invalid model name passed in model={bad_model}. "
                        f"Secret {api_key} {raw_canary}"
                    ),
                    "type": "None",
                    "param": "None",
                    "code": "400",
                }
            },
        )

    def generic_err_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500,
            json={
                "error": {"message": f"upstream crash {api_key} {raw_canary}"}
            },
        )

    bad_settings = Settings(
        openai_api_key=api_key,
        openai_base_url="https://example.invalid/v1",
        openai_model=bad_model,
        rcannon_kubeconfig_file=Path("/tmp/fake-kubeconfig"),
        allowed_namespaces=("demo",),
        rcannon_api_token=token,
    )
    http_bad = httpx.AsyncClient(
        transport=httpx.MockTransport(bad_model_handler)
    )
    bad_analysis = AnalysisService(bad_settings, http_client=http_bad)
    bad_service = RCAnnonService(
        bad_settings,
        analysis_service=bad_analysis,
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory(),
    )
    bad_app = create_app(bad_settings, service=bad_service)

    http_gen = httpx.AsyncClient(
        transport=httpx.MockTransport(generic_err_handler)
    )
    gen_analysis = AnalysisService(bad_settings, http_client=http_gen)
    gen_service = RCAnnonService(
        bad_settings,
        analysis_service=gen_analysis,
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory(),
    )
    gen_app = create_app(bad_settings, service=gen_service)

    try:
        with caplog.at_level(logging.INFO, logger="rcannon"):
            with TestClient(bad_app) as client:
                resp = client.post(
                    "/api/analyze",
                    headers=_auth_headers(token),
                    json={"namespace": "demo", "incident": "Pod failing"},
                )
                assert resp.status_code == 502
                body = resp.json()
                assert body["code"] == "invalid_model"
                assert "OPENAI_MODEL" in body["detail"]
                assert "docker compose up -d" in body["detail"]
                assert "same -f files" in body["detail"]
                assert "--force-recreate" not in body["detail"]
                for forbidden in (api_key, token, raw_canary, bad_model):
                    assert forbidden not in resp.text

            with TestClient(gen_app) as client:
                resp = client.post(
                    "/api/analyze",
                    headers=_auth_headers(token),
                    json={"namespace": "demo", "incident": "Pod failing"},
                )
                assert resp.status_code == 502
                assert resp.json() == {"detail": "RCA model analysis failed."}
                for forbidden in (api_key, token, raw_canary, bad_model):
                    assert forbidden not in resp.text
    finally:
        asyncio.run(http_bad.aclose())
        asyncio.run(http_gen.aclose())

    records = [r for r in caplog.records if r.name.startswith("rcannon")]
    for record in records:
        assert record.exc_info is None
        assert record.exc_text is None
    joined = "\n".join(r.getMessage() for r in records)
    assert (
        "REST request failed path=/api/analyze status=502 reason=invalid_model"
    ) in joined
    assert (
        "REST request failed path=/api/analyze status=502 "
        "reason=upstream_error"
    ) in joined
    for forbidden in (api_key, token, raw_canary, bad_model, "Traceback"):
        assert forbidden not in joined
