"""Tests for RCANNON_RESTRICT_NAMESPACES and namespace discovery."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient

from rcannon.config import Settings
from rcannon.contracts import IncidentContext, RCAReport, Workflow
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
    async def analyze(
        self,
        context: IncidentContext,
        workflow: Workflow | str | None = None,
    ) -> str | RCAReport:
        selected = (
            Workflow.BALANCED if workflow is None else Workflow(workflow)
        )
        if selected is Workflow.QUICK:
            return "Quick RCA."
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
    restrict_namespaces: bool = False,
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
        restrict_namespaces=restrict_namespaces,
        default_workflow=Workflow.BALANCED,
        rcannon_kubeconfig_file=kubeconfig,
        enable_local_mcp=False,
    )


def test_unrestricted_discovers_all_cluster_namespaces_without_all_option(
    tmp_path: Path,
) -> None:
    core_api = _FakeCoreApi(["payments", "demo", "default", "all"])
    # allowed_namespaces is ignored when restrict_namespaces=False.
    settings = _settings(
        tmp_path,
        restrict_namespaces=False,
        allowed_namespaces=("demo",),
    )
    collected: list[str] = []

    def _collector(
        *,
        namespace: str,
        criteria: Any,
        core_api: Any,
        custom_api: Any,
    ) -> dict[str, list[dict[str, Any]]]:
        collected.append(namespace)
        return {
            "manifests": [],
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
        html = page.text

        assert "All namespaces" not in html
        # "default" is listed first, followed alphabetically by others.
        default_pos = html.index('<option value="default">default</option>')
        all_ns_pos = html.index('<option value="all">all</option>')
        demo_pos = html.index('<option value="demo">demo</option>')
        pay_pos = html.index('<option value="payments">payments</option>')
        assert default_pos < all_ns_pos < demo_pos < pay_pos

        ns_resp = client.get("/api/namespaces", headers=AUTH_HEADERS)
        assert ns_resp.status_code == 200
        assert ns_resp.json() == {
            "namespaces": ["default", "all", "demo", "payments"],
            "restricted": False,
        }

        # A real Kubernetes namespace named "all" works normally.
        ok = client.post(
            "/api/analyze",
            headers=AUTH_HEADERS,
            json={"namespace": "all", "incident": "API pods crashing"},
        )
        assert ok.status_code == 200, ok.text
        assert collected == ["all"]

        # Omitting namespace is rejected (422).
        missing = client.post(
            "/api/analyze",
            headers=AUTH_HEADERS,
            json={"incident": "API pods crashing"},
        )
        assert missing.status_code == 422


def test_restrict_namespaces_true_enforces_allowlist(tmp_path: Path) -> None:
    core_api = _FakeCoreApi(["kube-system", "payments", "demo"])
    settings = _settings(
        tmp_path,
        restrict_namespaces=True,
        allowed_namespaces=("demo", "payments"),
    )
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        k8s_client_factory=lambda _: (core_api, object(), None),
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        page = client.get("/", headers={"Host": LOCAL_HOST})
        assert page.status_code == 200
        assert '<option value="demo">demo</option>' in page.text
        assert '<option value="payments">payments</option>' in page.text
        assert "kube-system" not in page.text

        ns_resp = client.get("/api/namespaces", headers=AUTH_HEADERS)
        assert ns_resp.status_code == 200
        assert ns_resp.json() == {
            "namespaces": ["demo", "payments"],
            "restricted": True,
        }

        denied = client.post(
            "/api/analyze",
            headers=AUTH_HEADERS,
            json={"namespace": "kube-system", "incident": "Pod crashing"},
        )
        assert denied.status_code == 403


def test_unrestricted_shows_disabled_placeholder_when_discovery_fails(
    tmp_path: Path,
) -> None:
    core_api = _FakeCoreApi(fail_list_status=403)
    settings = _settings(tmp_path, restrict_namespaces=False)
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        k8s_client_factory=lambda _: (core_api, object(), None),
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        page = client.get("/", headers={"Host": LOCAL_HOST})
        assert page.status_code == 200
        assert "No namespaces available" in page.text
        assert "RCANNON_RESTRICT_NAMESPACES" in page.text
        assert 'id="namespace" name="namespace" required disabled' in page.text


def test_restrict_namespaces_env_flag_parsing(tmp_path: Path) -> None:
    base_env = {
        "OPENAI_API_KEY": "sk-test",
        "RCANNON_ALLOWED_NAMESPACES": "demo",
    }
    default_cfg = Settings.from_env(base_env)
    assert default_cfg.restrict_namespaces is False

    restricted_cfg = Settings.from_env(
        {**base_env, "RCANNON_RESTRICT_NAMESPACES": "true"}
    )
    assert restricted_cfg.restrict_namespaces is True
    assert restricted_cfg.allowed_namespaces == ("demo",)
