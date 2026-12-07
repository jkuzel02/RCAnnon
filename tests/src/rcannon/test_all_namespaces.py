"""Tests for dynamic namespace discovery and default 'all' scope."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient

from rcannon.config import Settings
from rcannon.contracts import IncidentContext, RCAReport, Workflow
from rcannon.evidence import EvidenceReadError
from rcannon.server import create_app
from rcannon.service import RCAnnonService

LOCAL_CLIENT = ("127.0.0.1", 51234)
LOCAL_HOST = "127.0.0.1:8000"
AUTH_HEADERS = {"Authorization": "Bearer test-secret-token"}


class _FakeCoreApi:
    def __init__(
        self,
        namespaces: list[str] | None = None,
        *,
        fail_list_status: int | None = None,
    ) -> None:
        self._namespaces = namespaces or []
        self._fail_list_status = fail_list_status

    def list_namespace(self, **_kwargs: Any) -> Any:
        if self._fail_list_status is not None:
            err = RuntimeError("forbidden")
            err.status = self._fail_list_status  # type: ignore[attr-defined]
            raise err
        items = [
            SimpleNamespace(metadata=SimpleNamespace(name=ns))
            for ns in self._namespaces
        ]
        return SimpleNamespace(items=items)


class _StubAnalysisService:
    def __init__(self) -> None:
        self.contexts: list[IncidentContext] = []

    async def analyze(
        self,
        context: IncidentContext,
        workflow: Workflow | str | None = None,
    ) -> str | RCAReport:
        self.contexts.append(context)
        selected = (
            Workflow.BALANCED if workflow is None else Workflow(workflow)
        )
        if selected is Workflow.QUICK:
            return "Quick multi-namespace RCA."
        return RCAReport(
            cause="Pod failed in namespace payments.",
            causal_chain="payments/api exited with code 1.",
            supporting_evidence=["Pod payments/api CrashLoopBackOff"],
            remediation="Fix payments/api entrypoint.",
            recovery_check="Confirm payments/api reaches 1/1 Running.",
        )

    async def close(self) -> None:
        return None


def _settings(
    tmp_path: Path,
    *,
    allowed_namespaces: tuple[str, ...] = (),
    include_kubeconfig: bool = True,
) -> Settings:
    kubeconfig: Path | None = None
    if include_kubeconfig:
        kubeconfig = tmp_path / "kubeconfig.yaml"
        kubeconfig.write_text(
            "apiVersion: v1\nkind: Config\n", encoding="utf-8"
        )
    return Settings(
        openai_api_key="sk-test",
        rcannon_api_token="test-secret-token",
        allowed_namespaces=allowed_namespaces,
        default_workflow=Workflow.BALANCED,
        rca_kubeconfig_file=kubeconfig,
        enable_local_mcp=False,
    )


def test_ui_defaults_to_all_namespaces_and_discovers_cluster_namespaces(
    tmp_path: Path,
) -> None:
    core_api = _FakeCoreApi(["payments", "demo", "default"])
    settings = _settings(tmp_path, allowed_namespaces=())
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        k8s_client_factory=lambda _: (core_api, object(), None),
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        page = client.get("/", headers={"Host": LOCAL_HOST})
        assert page.status_code == 200
        html = page.text

        assert '<option value="all" selected>All namespaces</option>' in html
        assert '<option value="default">default</option>' in html
        assert '<option value="demo">demo</option>' in html
        assert '<option value="payments">payments</option>' in html
        assert "RCANNON_ALLOWED_NAMESPACES is empty" not in html
        assert 'id="namespace" name="namespace" required disabled' not in html

        ns_resp = client.get("/api/namespaces", headers=AUTH_HEADERS)
        assert ns_resp.status_code == 200
        assert ns_resp.json() == {
            "namespaces": ["default", "demo", "payments"],
            "default": "all",
        }


def test_allowlist_filters_discovered_namespaces_and_blocks_disallowed(
    tmp_path: Path,
) -> None:
    core_api = _FakeCoreApi(["kube-system", "payments", "demo"])
    settings = _settings(tmp_path, allowed_namespaces=("demo", "payments"))
    collected_namespaces: list[str] = []

    def _collector(
        *,
        namespace: str,
        criteria: Any,
        core_api: Any,
        custom_api: Any,
    ) -> dict[str, list[dict[str, Any]]]:
        collected_namespaces.append(namespace)
        return {
            "manifests": [
                {"kind": "Pod", "metadata": {"name": f"{namespace}-pod"}}
            ],
            "events": [],
            "logs": [],
            "metrics": [],
            "checks": [],
        }

    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_collector,
        k8s_client_factory=lambda _: (core_api, object(), None),
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        page = client.get("/", headers={"Host": LOCAL_HOST})
        assert page.status_code == 200
        assert '<option value="all" selected>All namespaces</option>' in (
            page.text
        )
        assert '<option value="demo">demo</option>' in page.text
        assert '<option value="payments">payments</option>' in page.text
        assert "kube-system" not in page.text

        # Non-allowlisted namespace is still denied.
        denied = client.post(
            "/api/analyze",
            headers=AUTH_HEADERS,
            json={"namespace": "kube-system", "incident": "Pod crashing"},
        )
        assert denied.status_code == 403

        # Omitting namespace defaults to "all" (allowlisted only).
        ok = client.post(
            "/api/analyze",
            headers=AUTH_HEADERS,
            json={"incident": "API pods crashing"},
        )
        assert ok.status_code == 200, ok.text
        assert collected_namespaces == ["demo", "payments"]


def test_all_namespaces_without_allowlist_skips_403_namespaces(
    tmp_path: Path,
) -> None:
    core_api = _FakeCoreApi(["kube-system", "demo", "payments"])
    settings = _settings(tmp_path, allowed_namespaces=())
    stub = _StubAnalysisService()

    def _collector(
        *,
        namespace: str,
        criteria: Any,
        core_api: Any,
        custom_api: Any,
    ) -> dict[str, list[dict[str, Any]]]:
        if namespace == "kube-system":
            raise EvidenceReadError("Kubernetes pods: HTTP 403")
        return {
            "manifests": [
                {
                    "kind": "Pod",
                    "metadata": {
                        "name": f"{namespace}-api",
                        "namespace": namespace,
                    },
                }
            ],
            "events": [],
            "logs": [],
            "metrics": [],
            "checks": [],
        }

    service = RCAnnonService(
        settings,
        analysis_service=stub,
        collector=_collector,
        k8s_client_factory=lambda _: (core_api, object(), None),
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        resp = client.post(
            "/api/analyze",
            headers=AUTH_HEADERS,
            json={"namespace": "all", "incident": "Pods failing to start"},
        )
        assert resp.status_code == 200, resp.text
        assert len(stub.contexts) == 1
        manifests = stub.contexts[0].resources
        names = [m["metadata"]["name"] for m in manifests]
        assert names == ["demo-api", "payments-api"]


def test_ui_list_namespaces_falls_back_when_cluster_list_forbidden(
    tmp_path: Path,
) -> None:
    core_api = _FakeCoreApi(fail_list_status=403)
    settings = _settings(tmp_path, allowed_namespaces=("demo",))
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        k8s_client_factory=lambda _: (core_api, object(), None),
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        page = client.get("/", headers={"Host": LOCAL_HOST})
        assert page.status_code == 200
        assert '<option value="all" selected>All namespaces</option>' in (
            page.text
        )
        assert '<option value="demo">demo</option>' in page.text
