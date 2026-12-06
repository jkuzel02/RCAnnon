"""Offline tests for the stateless same-origin RCAnnon browser UI."""

from html.parser import HTMLParser
from importlib.resources import files
import asyncio
import logging
from pathlib import Path
from typing import Any
from unittest.mock import Mock

from fastapi.testclient import TestClient
import httpx
import pytest

from rcannon.config import Settings
from rcannon.contracts import IncidentContext, RCAReport, Workflow
from rcannon.evidence import EvidenceReadError
from rcannon.server import create_app
from rcannon.service import RCAnnonService
from rcannon.ui import render_ui_page


LOCAL_CLIENT = ("127.0.0.1", 12345)
LOCAL_HOST = "127.0.0.1:8000"
LOCAL_ORIGIN = "http://127.0.0.1:8000"


def _settings(
    *,
    token: str | None = "ui-secret-bearer-token",
    namespaces: tuple[str, ...] = ("demo", "rca-01"),
    api_key: str | None = "ui-secret-openai-key",
    kubeconfig: Path | None = Path("/tmp/ui-secret-kubeconfig.yaml"),
    default_workflow: Workflow = Workflow.OPTIMAL,
    allow_remote_ui: bool = False,
    ui_loopback_publish: bool = False,
    enable_local_mcp: bool = False,
) -> Settings:
    return Settings(
        openai_api_key=api_key,
        rca_kubeconfig_file=kubeconfig,
        allowed_namespaces=namespaces,
        rcannon_api_token=token,
        default_workflow=default_workflow,
        allow_remote_ui=allow_remote_ui,
        ui_loopback_publish=ui_loopback_publish,
        enable_local_mcp=enable_local_mcp,
    )


def _sample_report(label: str = "optimal") -> RCAReport:
    return RCAReport(
        cause=f"Missing ConfigMap key ({label})",
        causal_chain=(
            "Pod references missing key -> CreateContainerConfigError"
        ),
        supporting_evidence=[
            "Pod event: Error: couldn't find key",
            "ConfigMap app-cfg has 0 matching keys",
        ],
        remediation="Add the missing key to ConfigMap app-cfg.",
        recovery_check="Pod reaches Running/Ready with 0 restarts.",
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
            return "Baseline free-text RCA.\nLine 2 <script>alert(1)</script>"
        if workflow == Workflow.MAS:
            return _sample_report("mas")
        return _sample_report("optimal")

    async def close(self) -> None:
        return None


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
    rca_kubeconfig_file: Path | None,
) -> tuple[Any, Any, Any]:
    return object(), object(), None


def _local_headers(
    *,
    host: str = LOCAL_HOST,
    origin: str | None = LOCAL_ORIGIN,
    content_type: str | None = "application/json",
    sec_fetch_site: str | None = "same-origin",
) -> dict[str, str]:
    headers: dict[str, str] = {"Host": host}
    if origin is not None:
        headers["Origin"] = origin
    if content_type is not None:
        headers["Content-Type"] = content_type
    if sec_fetch_site is not None:
        headers["Sec-Fetch-Site"] = sec_fetch_site
    return headers


def test_ui_serves_html_css_js_with_allowlist_and_default_workflow() -> None:
    settings = _settings(default_workflow=Workflow.MAS)
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        page = client.get("/", headers={"Host": LOCAL_HOST})
        assert page.status_code == 200
        assert "text/html" in page.headers["content-type"]
        assert page.headers["cache-control"] == "no-store"
        assert page.headers["x-content-type-options"] == "nosniff"
        assert page.headers["x-frame-options"] == "DENY"
        csp = page.headers["content-security-policy"]
        assert "script-src 'self'" in csp
        assert "'unsafe-inline'" not in csp

        html = page.text
        assert '<option value="demo">demo</option>' in html
        assert '<option value="rca-01">rca-01</option>' in html
        assert '<option value="mas" selected>' in html
        assert 'name="incident"' in html
        assert 'href="/ui/styles.css"' in html
        assert 'src="/ui/app.js"' in html
        assert "type=\"password\"" not in html.lower()

        css = client.get("/ui/styles.css", headers={"Host": LOCAL_HOST})
        assert css.status_code == 200
        assert "text/css" in css.headers["content-type"]
        assert css.headers["x-content-type-options"] == "nosniff"

        js = client.get("/ui/app.js", headers={"Host": LOCAL_HOST})
        assert js.status_code == 200
        assert "javascript" in js.headers["content-type"]
        assert js.headers["x-content-type-options"] == "nosniff"

        # Switching process default via REST updates UI selection.
        upd = client.put(
            "/api/workflows/default",
            headers={"Authorization": "Bearer ui-secret-bearer-token"},
            json={"workflow": "base"},
        )
        assert upd.status_code == 200
        refreshed = client.get("/", headers={"Host": LOCAL_HOST})
        assert refreshed.status_code == 200
        assert '<option value="base" selected>' in refreshed.text


def test_ui_renders_missing_kubeconfig_and_empty_allowlist_notices() -> None:
    settings = _settings(
        kubeconfig=None,
        namespaces=(),
        token="rcannon-local-test",
    )
    app = create_app(settings)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        page = client.get("/", headers={"Host": LOCAL_HOST})
        assert page.status_code == 200
        assert "RCA_KUBECONFIG_FILE" in page.text
        assert "RCANNON_ALLOWED_NAMESPACES" in page.text


def test_ui_analyze_all_modes_and_preserves_process_default() -> None:
    stub = _StubAnalysisService()
    settings = _settings(default_workflow=Workflow.OPTIMAL)
    service = RCAnnonService(
        settings,
        analysis_service=stub,
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)
    auth = {"Authorization": "Bearer ui-secret-bearer-token"}

    with TestClient(app, client=LOCAL_CLIENT) as client:
        # Baseline mode returns free text.
        base_resp = client.post(
            "/ui/analyze",
            headers=_local_headers(),
            json={
                "namespace": "demo",
                "incident": "Pod failing",
                "workflow": "base",
            },
        )
        assert base_resp.status_code == 200, base_resp.text
        base_data = base_resp.json()
        assert base_data["workflow"] == "base"
        assert isinstance(base_data["report"], str)
        assert "Baseline free-text RCA." in base_data["report"]

        # Optimal mode returns all five structured fields.
        opt_resp = client.post(
            "/ui/analyze",
            headers=_local_headers(),
            json={
                "namespace": "demo",
                "incident": "Pod failing",
                "workflow": "optimal",
            },
        )
        assert opt_resp.status_code == 200, opt_resp.text
        opt_data = opt_resp.json()
        assert opt_data["workflow"] == "optimal"
        assert set(opt_data["report"].keys()) == {
            "cause",
            "causal_chain",
            "supporting_evidence",
            "remediation",
            "recovery_check",
        }

        # MAS mode returns all five structured fields.
        mas_resp = client.post(
            "/ui/analyze",
            headers=_local_headers(),
            json={
                "namespace": "rca-01",
                "incident": "DNS lookup failing",
                "workflow": "mas",
            },
        )
        assert mas_resp.status_code == 200, mas_resp.text
        mas_data = mas_resp.json()
        assert mas_data["workflow"] == "mas"
        assert mas_data["report"]["cause"] == "Missing ConfigMap key (mas)"
        assert set(mas_data["report"].keys()) == {
            "cause",
            "causal_chain",
            "supporting_evidence",
            "remediation",
            "recovery_check",
        }

        # UI submissions must not mutate process-local default workflow.
        default_check = client.get("/api/workflows/default", headers=auth)
        assert default_check.status_code == 200
        assert default_check.json() == {"workflow": "optimal"}

        # Omitting workflow uses current process default workflow.
        upd = client.put(
            "/api/workflows/default",
            headers=auth,
            json={"workflow": "base"},
        )
        assert upd.status_code == 200
        default_run = client.post(
            "/ui/analyze",
            headers=_local_headers(),
            json={"namespace": "demo", "incident": "Pod failing"},
        )
        assert default_run.status_code == 200
        assert default_run.json()["workflow"] == "base"


def test_ui_dispatch_attaches_configured_bearer_and_ignores_client_auth(
) -> None:
    seen_api_auth: list[str | None] = []
    settings = _settings(token="server-configured-bearer-token")
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)

    @app.middleware("http")
    async def _capture_api_auth(request, call_next):
        if request.url.path == "/api/analyze":
            seen_api_auth.append(request.headers.get("authorization"))
        return await call_next(request)

    with TestClient(app, client=LOCAL_CLIENT) as client:
        headers = _local_headers()
        headers["Authorization"] = "Bearer attacker-supplied-token"
        resp = client.post(
            "/ui/analyze",
            headers=headers,
            json={
                "namespace": "demo",
                "incident": "Pod failing",
                "workflow": "optimal",
            },
        )
        assert resp.status_code == 200, resp.text
        assert seen_api_auth == ["Bearer server-configured-bearer-token"]
        assert "server-configured-bearer-token" not in resp.text
        assert "www-authenticate" not in resp.headers


def test_ui_unconfigured_token_and_missing_kubeconfig_errors() -> None:
    no_token_app = create_app(_settings(token=None))
    with TestClient(no_token_app, client=LOCAL_CLIENT) as client:
        resp = client.post(
            "/ui/analyze",
            headers=_local_headers(),
            json={"namespace": "demo", "incident": "Pod failing"},
        )
        assert resp.status_code == 503
        assert resp.json() == {
            "detail": "RCANNON_API_TOKEN is not configured."
        }

    no_kube_settings = _settings(
        kubeconfig=None,
        namespaces=(),
        token="rcannon-local-test",
    )
    no_kube_service = RCAnnonService(
        no_kube_settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
    )
    no_kube_app = create_app(no_kube_settings, service=no_kube_service)
    with TestClient(no_kube_app, client=LOCAL_CLIENT) as client:
        resp = client.post(
            "/ui/analyze",
            headers=_local_headers(),
            json={"namespace": "demo", "incident": "Pod failing"},
        )
        assert resp.status_code == 503
        assert resp.json() == {
            "detail": "RCA_KUBECONFIG_FILE is not configured."
        }


def test_ui_denied_namespace_and_upstream_error() -> None:
    calls: list[str] = []
    settings = _settings(namespaces=("demo",))
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(calls=calls),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        denied = client.post(
            "/ui/analyze",
            headers=_local_headers(),
            json={"namespace": "kube-system", "incident": "Pod failing"},
        )
        assert denied.status_code == 403
        assert calls == []

        bad_ns = client.post(
            "/ui/analyze",
            headers=_local_headers(),
            json={"namespace": "BAD_NS", "incident": "Pod failing"},
        )
        assert bad_ns.status_code == 400
        assert calls == []

    err_service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(
            error=EvidenceReadError("Kubernetes pods: HTTP 500")
        ),
        k8s_client_factory=_fake_k8s_factory,
    )
    err_app = create_app(settings, service=err_service)
    with TestClient(err_app, client=LOCAL_CLIENT) as client:
        failed = client.post(
            "/ui/analyze",
            headers=_local_headers(),
            json={"namespace": "demo", "incident": "Pod failing"},
        )
        assert failed.status_code == 502
        assert "HTTP 500" not in failed.text


def test_ui_rejects_invalid_content_type_and_payloads() -> None:
    settings = _settings()
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        # Strict JSON content-type enforcement.
        for bad_ct in (
            None,
            "text/plain",
            "application/x-www-form-urlencoded",
            "multipart/form-data",
            "application/json; charset=iso-8859-1",
        ):
            resp = client.post(
                "/ui/analyze",
                headers=_local_headers(content_type=bad_ct),
                content=b'{"namespace":"demo","incident":"Pod failing"}',
            )
            assert resp.status_code == 415

        # charset=utf-8 is accepted.
        ok = client.post(
            "/ui/analyze",
            headers=_local_headers(
                content_type="application/json; charset=utf-8"
            ),
            content=b'{"namespace":"demo","incident":"Pod failing"}',
        )
        assert ok.status_code == 200

        # Malformed JSON and non-object JSON rejected cleanly.
        for raw in (
            b"{invalid-canary-secret",
            b'["canary-secret"]',
            b'"canary-secret"',
            b"123",
            b"null",
        ):
            resp = client.post(
                "/ui/analyze",
                headers=_local_headers(),
                content=raw,
            )
            assert resp.status_code == 422
            assert "canary-secret" not in resp.text

        # Extra fields, invalid workflow, and blank incident rejected.
        for payload in (
            {
                "namespace": "demo",
                "incident": "Pod failing",
                "resources": [{"secret": "canary-secret"}],
            },
            {
                "namespace": "demo",
                "incident": "   ",
            },
            {
                "namespace": "demo",
                "incident": "Pod failing",
                "workflow": "unknown",
            },
            {
                "namespace": "",
                "incident": "Pod failing",
            },
        ):
            resp = client.post(
                "/ui/analyze",
                headers=_local_headers(),
                json=payload,
            )
            assert resp.status_code == 422
            assert "canary-secret" not in resp.text


def test_ui_local_by_default_blocks_remote_and_cross_origin() -> None:
    calls: list[str] = []
    settings = _settings(allow_remote_ui=False)
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(calls=calls),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)

    # Remote client cannot read UI or trigger analysis even with spoofed
    # localhost headers and X-Forwarded-For.
    with TestClient(app, client=("10.0.0.5", 12345)) as remote:
        spoofed = {
            "Host": LOCAL_HOST,
            "Origin": LOCAL_ORIGIN,
            "X-Forwarded-For": "127.0.0.1",
            "Content-Type": "application/json",
            "Sec-Fetch-Site": "same-origin",
        }
        assert remote.get("/", headers={"Host": LOCAL_HOST}).status_code == 403
        assert (
            remote.get("/ui/styles.css", headers={"Host": LOCAL_HOST})
            .status_code
            == 403
        )
        assert (
            remote.get("/ui/app.js", headers={"Host": LOCAL_HOST}).status_code
            == 403
        )
        assert (
            remote.post(
                "/ui/analyze",
                headers=spoofed,
                json={"namespace": "demo", "incident": "Pod failing"},
            ).status_code
            == 403
        )
    assert calls == []

    # Local client rejected on bad Host, missing/bad Origin, or
    # cross-site Sec-Fetch-Site.
    with TestClient(app, client=LOCAL_CLIENT) as local:
        assert (
            local.get("/", headers={"Host": "evil.example.com"}).status_code
            == 403
        )
        # Missing Origin on POST.
        assert (
            local.post(
                "/ui/analyze",
                headers=_local_headers(origin=None),
                json={"namespace": "demo", "incident": "Pod failing"},
            ).status_code
            == 403
        )
        # Cross-origin, host-, port-, or scheme-mismatched Origin.
        for bad_origin in (
            "https://evil.example.com",
            "http://localhost:8000",
            "http://127.0.0.1:9999",
            "https://127.0.0.1:8000",
            "null",
            "http://127.0.0.1:8000/path",
        ):
            resp = local.post(
                "/ui/analyze",
                headers=_local_headers(origin=bad_origin),
                json={"namespace": "demo", "incident": "Pod failing"},
            )
            assert resp.status_code == 403, bad_origin

        # Cross-site Sec-Fetch-Site rejected.
        for bad_fetch_site in ("cross-site", "same-site", "none"):
            resp = local.post(
                "/ui/analyze",
                headers=_local_headers(sec_fetch_site=bad_fetch_site),
                json={"namespace": "demo", "incident": "Pod failing"},
            )
            assert resp.status_code == 403, bad_fetch_site
    assert calls == []

    # IPv6 loopback with matching Host and Origin succeeds.
    with TestClient(app, client=("::1", 12345)) as ipv6_local:
        ok = ipv6_local.post(
            "/ui/analyze",
            headers=_local_headers(
                host="[::1]:8000",
                origin="http://[::1]:8000",
            ),
            json={"namespace": "demo", "incident": "Pod failing"},
        )
        assert ok.status_code == 200, ok.text


def test_ui_gateway_mode_allows_remote_same_origin_and_blocks_cross_origin(
) -> None:
    settings = _settings(allow_remote_ui=True)
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=("10.0.0.5", 12345)) as gateway_client:
        page = gateway_client.get(
            "/", headers={"Host": "rcannon.example.com"}
        )
        assert page.status_code == 200

        # HTTPS gateway terminating TLS in front of HTTP app.
        ok = gateway_client.post(
            "/ui/analyze",
            headers=_local_headers(
                host="rcannon.example.com",
                origin="https://rcannon.example.com",
            ),
            json={"namespace": "demo", "incident": "Pod failing"},
        )
        assert ok.status_code == 200, ok.text

        # Cross-origin still rejected even in gateway mode.
        cross = gateway_client.post(
            "/ui/analyze",
            headers=_local_headers(
                host="rcannon.example.com",
                origin="https://evil.example.com",
            ),
            json={"namespace": "demo", "incident": "Pod failing"},
        )
        assert cross.status_code == 403

        # Missing Origin still rejected in gateway mode.
        missing = gateway_client.post(
            "/ui/analyze",
            headers=_local_headers(
                host="rcannon.example.com",
                origin=None,
            ),
            json={"namespace": "demo", "incident": "Pod failing"},
        )
        assert missing.status_code == 403


def test_ui_no_credential_exposure_in_assets_responses_or_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    token = "canary-bearer-token-999"
    api_key = "sk-canary-openai-key-999"
    kube_path = Path("/tmp/canary-kubeconfig-999.yaml")
    evidence_canary = "canary-pod-secret-999"
    incident_canary = "canary-incident-text-999"

    core_api = Mock()
    core_api.api_client.sanitize_for_serialization.side_effect = (
        lambda obj: obj
    )
    core_api.list_namespaced_pod.return_value.items = [{
        "metadata": {"name": "web-1", "namespace": "demo"},
        "spec": {
            "containers": [{
                "name": "app",
                "env": [{"name": "API_TOKEN", "value": evidence_canary}],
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
        f"Authorization: Bearer {evidence_canary}\n"
    )
    custom_api = Mock()
    custom_api.list_namespaced_custom_object.return_value = {"items": []}
    api_client = Mock()

    seen_contexts: list[IncidentContext] = []

    class _CapturingAnalysis(_StubAnalysisService):
        async def analyze(
            self,
            context: IncidentContext,
            workflow: Workflow | str | None = None,
        ) -> str | RCAReport:
            seen_contexts.append(context)
            return await super().analyze(context, workflow=workflow)

    settings = _settings(
        token=token,
        api_key=api_key,
        kubeconfig=kube_path,
    )
    service = RCAnnonService(
        settings,
        analysis_service=_CapturingAnalysis(),
        k8s_client_factory=lambda _k: (core_api, custom_api, api_client),
    )
    app = create_app(settings, service=service)

    with caplog.at_level(logging.INFO, logger="rcannon"):
        with TestClient(app, client=LOCAL_CLIENT) as client:
            responses = [
                client.get("/", headers={"Host": LOCAL_HOST}),
                client.get("/ui/styles.css", headers={"Host": LOCAL_HOST}),
                client.get("/ui/app.js", headers={"Host": LOCAL_HOST}),
                client.post(
                    "/ui/analyze",
                    headers=_local_headers(),
                    json={
                        "namespace": "demo",
                        "incident": incident_canary,
                        "workflow": "optimal",
                    },
                ),
            ]
            for resp in responses:
                assert resp.status_code == 200
                for secret in (
                    token,
                    api_key,
                    str(kube_path),
                    evidence_canary,
                ):
                    assert secret not in resp.text
                    for header_val in resp.headers.values():
                        assert secret not in header_val

    assert len(seen_contexts) == 1
    assert evidence_canary not in seen_contexts[0].model_dump_json()

    joined_logs = "\n".join(
        r.getMessage() for r in caplog.records if r.name.startswith("rcannon")
    )
    for forbidden in (
        token,
        api_key,
        str(kube_path),
        evidence_canary,
        incident_canary,
    ):
        assert forbidden not in joined_logs


def test_ui_assets_enforce_safe_dom_rendering_and_five_fields() -> None:
    ui_pkg = files("rcannon.ui")
    html = ui_pkg.joinpath("index.html").read_text(encoding="utf-8")
    js = ui_pkg.joinpath("app.js").read_text(encoding="utf-8")
    css = ui_pkg.joinpath("styles.css").read_text(encoding="utf-8")

    assert css.strip()
    assert "<script>" not in html.lower()
    assert "onerror=" not in html.lower()
    assert "onclick=" not in html.lower()

    for unsafe_sink in (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        "eval(",
        "new Function",
    ):
        assert unsafe_sink not in js

    assert "textContent" in js
    for field_name in (
        "cause",
        "causal_chain",
        "supporting_evidence",
        "remediation",
        "recovery_check",
    ):
        assert field_name in js


def test_ui_rejects_duplicate_headers_bad_get_origin_and_gateway_ports(
) -> None:
    local_settings = _settings(allow_remote_ui=False)
    local_service = RCAnnonService(
        local_settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    local_app = create_app(local_settings, service=local_service)

    gw_settings = _settings(allow_remote_ui=True)
    gw_service = RCAnnonService(
        gw_settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    gw_app = create_app(gw_settings, service=gw_service)

    async def _run() -> None:
        transport = httpx.ASGITransport(app=local_app, client=LOCAL_CLIENT)
        async with httpx.AsyncClient(
            transport=transport, base_url=LOCAL_ORIGIN
        ) as client:
            # Duplicate Host -> 403.
            dup_host = await client.get(
                "/",
                headers=[("host", LOCAL_HOST), ("host", "localhost:8000")],
            )
            assert dup_host.status_code == 403

            # Cross-origin Origin on GET -> 403.
            bad_get_origin = await client.get(
                "/",
                headers={
                    "host": LOCAL_HOST,
                    "origin": "https://evil.example.com",
                },
            )
            assert bad_get_origin.status_code == 403

            # Duplicate Origin -> 403.
            dup_origin = await client.post(
                "/ui/analyze",
                headers=[
                    ("host", LOCAL_HOST),
                    ("origin", LOCAL_ORIGIN),
                    ("origin", LOCAL_ORIGIN),
                    ("content-type", "application/json"),
                ],
                content=b'{"namespace":"demo","incident":"Pod failing"}',
            )
            assert dup_origin.status_code == 403

            # Duplicate Sec-Fetch-Site -> 403.
            dup_fetch = await client.post(
                "/ui/analyze",
                headers=[
                    ("host", LOCAL_HOST),
                    ("origin", LOCAL_ORIGIN),
                    ("sec-fetch-site", "same-origin"),
                    ("sec-fetch-site", "same-origin"),
                    ("content-type", "application/json"),
                ],
                content=b'{"namespace":"demo","incident":"Pod failing"}',
            )
            assert dup_fetch.status_code == 403

            # Duplicate Content-Type -> 415.
            dup_ct = await client.post(
                "/ui/analyze",
                headers=[
                    ("host", LOCAL_HOST),
                    ("origin", LOCAL_ORIGIN),
                    ("content-type", "application/json"),
                    ("content-type", "application/json"),
                ],
                content=b'{"namespace":"demo","incident":"Pod failing"}',
            )
            assert dup_ct.status_code == 415

        gw_transport = httpx.ASGITransport(
            app=gw_app, client=("10.0.0.5", 12345)
        )
        async with httpx.AsyncClient(
            transport=gw_transport, base_url="http://rcannon.example.com"
        ) as gw_client:
            # Explicit gateway port must match Origin port.
            ok_port = await gw_client.post(
                "/ui/analyze",
                headers={
                    "host": "rcannon.example.com:8443",
                    "origin": "https://rcannon.example.com:8443",
                    "content-type": "application/json",
                },
                content=b'{"namespace":"demo","incident":"Pod failing"}',
            )
            assert ok_port.status_code == 200

            bad_port = await gw_client.post(
                "/ui/analyze",
                headers={
                    "host": "rcannon.example.com:8443",
                    "origin": "https://rcannon.example.com:9443",
                    "content-type": "application/json",
                },
                content=b'{"namespace":"demo","incident":"Pod failing"}',
            )
            assert bad_port.status_code == 403

            nondefault_port = await gw_client.post(
                "/ui/analyze",
                headers={
                    "host": "rcannon.example.com",
                    "origin": "https://rcannon.example.com:9443",
                    "content-type": "application/json",
                },
                content=b'{"namespace":"demo","incident":"Pod failing"}',
            )
            assert nondefault_port.status_code == 403

    asyncio.run(_run())


def test_ui_missing_openai_key_unexpected_error_and_html_escaping() -> None:
    no_key_settings = _settings(api_key=None)
    no_key_service = RCAnnonService(
        no_key_settings,
        analysis_service=None,
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    no_key_app = create_app(no_key_settings, service=no_key_service)
    with TestClient(no_key_app, client=LOCAL_CLIENT) as client:
        resp = client.post(
            "/ui/analyze",
            headers=_local_headers(),
            json={"namespace": "demo", "incident": "Pod failing"},
        )
        assert resp.status_code == 503
        assert resp.json() == {"detail": "OPENAI_API_KEY is not configured."}

    class _ExplodingAnalysis(_StubAnalysisService):
        async def analyze(
            self,
            context: IncidentContext,
            workflow: Workflow | str | None = None,
        ) -> str | RCAReport:
            raise RuntimeError("secret-internal-crash-canary")

    boom_settings = _settings(token="secret-bearer-canary")
    boom_service = RCAnnonService(
        boom_settings,
        analysis_service=_ExplodingAnalysis(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    boom_app = create_app(boom_settings, service=boom_service)
    with TestClient(boom_app, client=LOCAL_CLIENT) as client:
        resp = client.post(
            "/ui/analyze",
            headers=_local_headers(),
            json={"namespace": "demo", "incident": "Pod failing"},
        )
        assert resp.status_code == 500
        assert resp.json() == {"detail": "Internal server error."}
        assert "secret-internal-crash-canary" not in resp.text
        assert "secret-bearer-canary" not in resp.text

    rendered = render_ui_page(
        allowed_namespaces=('demo"><script>alert(1)</script>',),
        workflows=["base", "optimal", "mas"],
        default_workflow=Workflow.OPTIMAL,
        kubeconfig_configured=True,
        api_token_configured=True,
    )
    assert "<script>alert(1)</script>" not in rendered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered


def test_ui_default_settings_deny_docker_bridge_peer() -> None:
    calls: list[str] = []
    settings = _settings(allow_remote_ui=False, ui_loopback_publish=False)
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(calls=calls),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)

    for bridge_peer in (("172.17.0.1", 43210), ("172.18.0.1", 43210)):
        with TestClient(app, client=bridge_peer) as bridge:
            assert bridge.get(
                "/",
                headers={
                    "Host": LOCAL_HOST,
                    "X-Forwarded-For": "127.0.0.1",
                },
            ).status_code == 403
            assert bridge.get(
                "/ui/styles.css", headers={"Host": LOCAL_HOST}
            ).status_code == 403
            assert bridge.get(
                "/ui/app.js", headers={"Host": LOCAL_HOST}
            ).status_code == 403
            headers = _local_headers()
            headers["X-Forwarded-For"] = "127.0.0.1"
            assert bridge.post(
                "/ui/analyze",
                headers=headers,
                json={"namespace": "demo", "incident": "Pod failing"},
            ).status_code == 403
    assert calls == []


def test_ui_loopback_publish_allows_bridge_and_keeps_guards_and_mcp() -> None:
    calls: list[str] = []
    settings = _settings(
        allow_remote_ui=False,
        ui_loopback_publish=True,
        enable_local_mcp=True,
    )
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(calls=calls),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)

    # Bridge peers succeed with exact loopback Host and same-origin
    # Origin, including ephemeral host ports (-p 127.0.0.1::8000).
    for peer, host, origin in (
        (("172.17.0.1", 41000), "127.0.0.1:8000", "http://127.0.0.1:8000"),
        (("172.18.0.1", 41001), "127.0.0.1:32768", "http://127.0.0.1:32768"),
        (("192.168.65.1", 41002), "localhost:8000", "http://localhost:8000"),
        (("fd00::1", 41003), "[::1]:8000", "http://[::1]:8000"),
        (
            ("::ffff:172.17.0.1", 41004),
            "127.0.0.1:8000",
            "http://127.0.0.1:8000",
        ),
        (LOCAL_CLIENT, LOCAL_HOST, LOCAL_ORIGIN),
    ):
        with TestClient(app, client=peer) as client:
            assert client.get("/", headers={"Host": host}).status_code == 200
            assert client.get(
                "/ui/styles.css", headers={"Host": host}
            ).status_code == 200
            assert client.get(
                "/ui/app.js", headers={"Host": host}
            ).status_code == 200
            resp = client.post(
                "/ui/analyze",
                headers=_local_headers(host=host, origin=origin),
                json={"namespace": "demo", "incident": "Pod failing"},
            )
            assert resp.status_code == 200, (peer, resp.text)

    calls.clear()

    # Public/non-bridge peers remain denied even with spoofed headers.
    for public_peer in (("203.0.113.5", 42000), ("8.8.8.8", 42001)):
        with TestClient(app, client=public_peer) as remote:
            spoofed = _local_headers()
            spoofed["X-Forwarded-For"] = "127.0.0.1"
            assert remote.get(
                "/",
                headers={
                    "Host": LOCAL_HOST,
                    "X-Forwarded-For": "127.0.0.1",
                },
            ).status_code == 403
            assert remote.post(
                "/ui/analyze",
                headers=spoofed,
                json={"namespace": "demo", "incident": "Pod failing"},
            ).status_code == 403

    # Bridge peer still enforces exact loopback Host, same-origin
    # Origin, Sec-Fetch-Site, and ignores forwarded headers.
    with TestClient(app, client=("172.17.0.1", 43000)) as bridge:
        for bad_host in (
            "rcannon.example.com",
            "172.17.0.2:8000",
            "evil.example.com",
        ):
            assert bridge.get(
                "/",
                headers={
                    "Host": bad_host,
                    "X-Forwarded-Host": LOCAL_HOST,
                },
            ).status_code == 403
            bad_post = _local_headers(
                host=bad_host,
                origin=f"http://{bad_host}",
            )
            bad_post["X-Forwarded-Host"] = LOCAL_HOST
            assert bridge.post(
                "/ui/analyze",
                headers=bad_post,
                json={"namespace": "demo", "incident": "Pod failing"},
            ).status_code == 403

        # Cross-origin Origin on GET rejected.
        assert bridge.get(
            "/",
            headers={
                "Host": LOCAL_HOST,
                "Origin": "https://evil.example.com",
            },
        ).status_code == 403

        # Missing Origin on POST rejected.
        assert bridge.post(
            "/ui/analyze",
            headers=_local_headers(origin=None),
            json={"namespace": "demo", "incident": "Pod failing"},
        ).status_code == 403

        # Mismatched host, port, or scheme (ignoring forwarded proto).
        for bad_origin in (
            "https://evil.example.com",
            "http://localhost:8000",
            "http://127.0.0.1:9999",
            "https://127.0.0.1:8000",
            "null",
        ):
            headers = _local_headers(origin=bad_origin)
            headers["X-Forwarded-Proto"] = "https"
            assert bridge.post(
                "/ui/analyze",
                headers=headers,
                json={"namespace": "demo", "incident": "Pod failing"},
            ).status_code == 403, bad_origin

        # Cross-site Sec-Fetch-Site rejected.
        for bad_site in ("cross-site", "same-site", "none"):
            assert bridge.post(
                "/ui/analyze",
                headers=_local_headers(sec_fetch_site=bad_site),
                json={"namespace": "demo", "incident": "Pod failing"},
            ).status_code == 403, bad_site

        # MCP remains strictly loopback-only and rejects bridge peers.
        mcp_resp = bridge.post(
            "/mcp",
            headers={
                "Host": LOCAL_HOST,
                "X-Forwarded-For": "127.0.0.1",
            },
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )
        assert mcp_resp.status_code == 403

    assert calls == []


class _ThemeToggleParser(HTMLParser):
    """Extract the #theme-toggle button inside .site-header."""

    def __init__(self) -> None:
        super().__init__()
        self._in_header = False
        self._header_depth = 0
        self._in_button = False
        self._button_depth = 0
        self._current_svg: dict[str, Any] | None = None
        self.found_in_header = False
        self.button_attrs: dict[str, str | None] = {}
        self.button_text: list[str] = []
        self.svgs: list[dict[str, Any]] = []

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        attr_map = dict(attrs)
        if tag == "header":
            classes = (attr_map.get("class") or "").split()
            if "site-header" in classes:
                self._in_header = True
                self._header_depth = 1
                return
        elif self._in_header:
            self._header_depth += 1

        if (
            self._in_header
            and not self._in_button
            and tag == "button"
            and attr_map.get("id") == "theme-toggle"
        ):
            self._in_button = True
            self._button_depth = 1
            self.found_in_header = True
            self.button_attrs = attr_map
            return

        if self._in_button:
            self._button_depth += 1
            if tag == "svg":
                self._current_svg = {
                    "attrs": attr_map,
                    "children": [],
                }
                self.svgs.append(self._current_svg)
            elif self._current_svg is not None:
                self._current_svg["children"].append((tag, attr_map))

    def handle_endtag(self, tag: str) -> None:
        if self._in_button:
            if tag == "svg" and self._current_svg is not None:
                self._current_svg = None
            self._button_depth -= 1
            if self._button_depth == 0:
                self._in_button = False
        if self._in_header:
            self._header_depth -= 1
            if self._header_depth == 0:
                self._in_header = False

    def handle_data(self, data: str) -> None:
        if self._in_button:
            self.button_text.append(data)


def test_ui_preserves_removed_subtitle_and_exposes_accessible_theme_toggle(
) -> None:
    settings = _settings()
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        page = client.get("/", headers={"Host": LOCAL_HOST})
        assert page.status_code == 200
        csp = page.headers["content-security-policy"]
        assert "script-src 'self'" in csp
        assert "style-src 'self'" in csp
        assert "img-src 'self'" in csp
        assert "'unsafe-inline'" not in csp
        assert "data:" not in csp

        html = page.text
        assert "Stateless Kubernetes Root Cause Analysis" not in html
        assert "Dark mode" not in html

        parser = _ThemeToggleParser()
        parser.feed(html)
        assert parser.found_in_header is True
        assert parser.button_attrs.get("id") == "theme-toggle"
        assert parser.button_attrs.get("type") == "button"
        assert "btn-theme" in (
            parser.button_attrs.get("class") or ""
        ).split()
        assert (
            parser.button_attrs.get("aria-label") == "Switch to dark mode"
        )
        assert parser.button_attrs.get("title") == "Switch to dark mode"
        assert "aria-pressed" not in parser.button_attrs
        assert "style" not in parser.button_attrs
        assert "".join(parser.button_text).strip() == ""

        assert len(parser.svgs) == 2
        by_role: dict[str, dict[str, Any]] = {}
        for svg in parser.svgs:
            attrs = svg["attrs"]
            assert attrs.get("aria-hidden") == "true"
            assert attrs.get("focusable") == "false"
            assert "style" not in attrs
            classes = (attrs.get("class") or "").split()
            if "theme-icon-moon" in classes:
                by_role["moon"] = svg
            elif "theme-icon-sun" in classes:
                by_role["sun"] = svg

        assert set(by_role.keys()) == {"moon", "sun"}
        moon_tags = [tag for tag, _ in by_role["moon"]["children"]]
        sun_tags = [tag for tag, _ in by_role["sun"]["children"]]
        assert "path" in moon_tags
        assert "circle" in sun_tags
        assert sun_tags.count("line") >= 8

        css = client.get("/ui/styles.css", headers={"Host": LOCAL_HOST}).text
        assert "prefers-color-scheme: dark" in css
        assert '[data-theme="dark"]' in css
        assert '[data-theme="light"]' in css
        assert ".btn-theme:focus-visible" in css
        assert ".theme-icon-moon" in css
        assert ".theme-icon-sun" in css
        assert ':root[data-theme="dark"] .theme-icon-moon' in css
        assert ':root[data-theme="dark"] .theme-icon-sun' in css
        assert ':root[data-theme="light"] .theme-icon-moon' in css
        assert ':root[data-theme="light"] .theme-icon-sun' in css
        assert ':root:not([data-theme="light"]) .theme-icon-moon' in css
        assert ':root:not([data-theme="light"]) .theme-icon-sun' in css
        assert "aria-pressed" not in css

        js = client.get("/ui/app.js", headers={"Host": LOCAL_HOST}).text
        assert "theme-toggle" in js
        assert "prefers-color-scheme: dark" in js
        assert "localStorage" in js
        assert "dataset.theme" in js
        assert "aria-label" in js
        assert "Switch to light mode" in js
        assert "Switch to dark mode" in js
        assert "aria-pressed" not in js


def test_ui_empty_allowlist_and_no_kubeconfig_return_logged_config_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    calls: list[str] = []
    stub = _StubAnalysisService()

    # Default Compose quick-start: no kubeconfig, empty allowlist,
    # local test token. Submitting the form with empty namespace and a
    # valid incident must hit /ui/analyze, log the failure, and return
    # a clear 503 configuration error without calling K8s or the model.
    quick_settings = _settings(
        kubeconfig=None,
        namespaces=(),
        token="rcannon-local-test",
    )
    quick_service = RCAnnonService(
        quick_settings,
        analysis_service=stub,
        collector=_fake_collector_factory(calls=calls),
    )
    quick_app = create_app(quick_settings, service=quick_service)

    with caplog.at_level(logging.INFO, logger="rcannon"):
        with TestClient(quick_app, client=LOCAL_CLIENT) as client:
            resp = client.post(
                "/ui/analyze",
                headers=_local_headers(),
                json={
                    "namespace": "",
                    "incident": "Pods stuck in CrashLoopBackOff",
                    "workflow": "optimal",
                },
            )
            assert resp.status_code == 503
            assert resp.json() == {
                "detail": "RCA_KUBECONFIG_FILE is not configured."
            }
            # Blank incident fails validation even when unconfigured.
            blank_inc = client.post(
                "/ui/analyze",
                headers=_local_headers(),
                json={
                    "namespace": "",
                    "incident": "   ",
                    "workflow": "optimal",
                },
            )
            assert blank_inc.status_code == 422
            # Strict same-origin blocks cross-origin when unconfigured.
            cross = client.post(
                "/ui/analyze",
                headers=_local_headers(origin="https://evil.example.com"),
                json={"namespace": "", "incident": "Pods crashing"},
            )
            assert cross.status_code == 403

    assert calls == []
    assert stub.calls == []
    joined = "\n".join(
        r.getMessage() for r in caplog.records if r.name.startswith("rcannon")
    )
    assert "Browser UI request started path=/ui/analyze" in joined
    assert "Browser UI request failed path=/ui/analyze status=503" in joined
    assert "reason=configuration_error" in joined
    assert "duration_ms=" in joined

    # Kubeconfig set, token set, but RCANNON_ALLOWED_NAMESPACES empty.
    caplog.clear()
    empty_ns_settings = _settings(namespaces=())
    empty_ns_service = RCAnnonService(
        empty_ns_settings,
        analysis_service=stub,
        collector=_fake_collector_factory(calls=calls),
        k8s_client_factory=_fake_k8s_factory,
    )
    empty_ns_app = create_app(empty_ns_settings, service=empty_ns_service)
    with caplog.at_level(logging.INFO, logger="rcannon"):
        with TestClient(empty_ns_app, client=LOCAL_CLIENT) as client:
            resp = client.post(
                "/ui/analyze",
                headers=_local_headers(),
                json={"namespace": "", "incident": "Pods crashing"},
            )
            assert resp.status_code == 503
            assert resp.json() == {
                "detail": "RCANNON_ALLOWED_NAMESPACES is not configured."
            }
            # Non-empty unallowlisted namespace is still denied (403).
            denied = client.post(
                "/ui/analyze",
                headers=_local_headers(),
                json={"namespace": "kube-system", "incident": "Pods crashing"},
            )
            assert denied.status_code == 403
    assert calls == []
    assert stub.calls == []

    # Missing bearer token with empty allowlist returns 503 token error.
    no_tok_app = create_app(
        _settings(kubeconfig=None, namespaces=(), token=None)
    )
    with TestClient(no_tok_app, client=LOCAL_CLIENT) as client:
        resp = client.post(
            "/ui/analyze",
            headers=_local_headers(),
            json={"namespace": "", "incident": "Pods crashing"},
        )
        assert resp.status_code == 503
        assert resp.json() == {
            "detail": "RCANNON_API_TOKEN is not configured."
        }


def test_ui_logging_start_outcomes_server_failures_and_redaction(
    caplog: pytest.LogCaptureFixture,
) -> None:
    query_canary = "query-secret-canary-777"
    incident_canary = "ui-incident-canary-777"
    header_canary = "https://evil-header-canary.example"
    crash_canary = "ui-crash-secret-canary-777"
    token_canary = "ui-token-canary-777"

    settings = _settings(token=token_canary)
    ok_service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    ok_app = create_app(settings, service=ok_service)

    class _CrashingAnalysis(_StubAnalysisService):
        async def analyze(
            self,
            context: IncidentContext,
            workflow: Workflow | str | None = None,
        ) -> str | RCAReport:
            raise RuntimeError(crash_canary)

    crash_service = RCAnnonService(
        settings,
        analysis_service=_CrashingAnalysis(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    crash_app = create_app(settings, service=crash_service)

    with caplog.at_level(logging.INFO, logger="rcannon"):
        with TestClient(ok_app, client=LOCAL_CLIENT) as client:
            # Routine UI asset GETs must not emit repetitive logs.
            caplog.clear()
            assert (
                client.get("/", headers={"Host": LOCAL_HOST}).status_code
                == 200
            )
            assert (
                client.get("/ui/styles.css", headers={"Host": LOCAL_HOST})
                .status_code
                == 200
            )
            assert (
                client.get("/ui/app.js", headers={"Host": LOCAL_HOST})
                .status_code
                == 200
            )
            assert [
                r for r in caplog.records if r.name.startswith("rcannon")
            ] == []

            # Successful POST /ui/analyze with query string canary.
            ok_resp = client.post(
                f"/ui/analyze?secret={query_canary}",
                headers=_local_headers(),
                json={
                    "namespace": "demo",
                    "incident": incident_canary,
                    "workflow": "optimal",
                },
            )
            assert ok_resp.status_code == 200

            # 403 origin, 415 media type, 422 payload, 403 namespace.
            assert (
                client.post(
                    f"/ui/analyze?secret={query_canary}",
                    headers=_local_headers(origin=header_canary),
                    json={"namespace": "demo", "incident": incident_canary},
                ).status_code
                == 403
            )
            assert (
                client.post(
                    "/ui/analyze",
                    headers=_local_headers(content_type="text/plain"),
                    content=b"{}",
                ).status_code
                == 415
            )
            assert (
                client.post(
                    "/ui/analyze",
                    headers=_local_headers(),
                    json={"namespace": "demo", "incident": "   "},
                ).status_code
                == 422
            )
            assert (
                client.post(
                    "/ui/analyze",
                    headers=_local_headers(),
                    json={
                        "namespace": "kube-system",
                        "incident": incident_canary,
                    },
                ).status_code
                == 403
            )

        # 500 unexpected server failure in /ui/analyze.
        with TestClient(crash_app, client=LOCAL_CLIENT) as client:
            err_resp = client.post(
                f"/ui/analyze?secret={query_canary}",
                headers=_local_headers(),
                json={"namespace": "demo", "incident": incident_canary},
            )
            assert err_resp.status_code == 500
            assert err_resp.json() == {"detail": "Internal server error."}

    rcannon_records = [
        r for r in caplog.records if r.name.startswith("rcannon")
    ]
    for record in rcannon_records:
        assert record.exc_info is None
        assert record.exc_text is None
    joined = "\n".join(r.getMessage() for r in rcannon_records)

    assert "Browser UI request started path=/ui/analyze workflow=optimal" in (
        joined
    )
    assert (
        "Browser UI request completed path=/ui/analyze status=200 "
        "workflow=optimal duration_ms="
    ) in joined
    assert "Browser UI request rejected path=/ui/analyze status=403" in joined
    assert "Browser UI request failed path=/ui/analyze status=415" in joined
    assert "Browser UI request failed path=/ui/analyze status=422" in joined
    assert (
        "Browser UI request failed path=/ui/analyze status=403 "
        "reason=namespace_denied duration_ms="
    ) in joined
    assert "Browser UI request failed path=/ui/analyze status=500" in joined

    for forbidden in (
        query_canary,
        incident_canary,
        header_canary,
        crash_canary,
        token_canary,
        "Traceback",
    ):
        assert forbidden not in joined


def test_ui_index_server_failure_logs_sanitized_status_and_duration(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    render_canary = "render-ui-crash-canary-999"

    def _boom_render(**_kwargs: Any) -> str:
        raise RuntimeError(render_canary)

    monkeypatch.setattr("rcannon.server.render_ui_page", _boom_render)
    app = create_app(_settings())

    with caplog.at_level(logging.INFO, logger="rcannon"):
        with TestClient(
            app, client=LOCAL_CLIENT, raise_server_exceptions=False
        ) as client:
            resp = client.get(
                "/?secret=index-query-canary",
                headers={"Host": LOCAL_HOST},
            )
            assert resp.status_code == 500
            assert resp.json() == {"detail": "Internal server error."}
            assert render_canary not in resp.text

    records = [r for r in caplog.records if r.name.startswith("rcannon")]
    for record in records:
        assert record.exc_info is None
        assert record.exc_text is None
    joined = "\n".join(r.getMessage() for r in records)
    assert (
        "Browser UI request failed path=/ status=500 "
        "reason=unexpected_error error_type=RuntimeError duration_ms="
    ) in joined
    assert render_canary not in joined
    assert "index-query-canary" not in joined


def test_ui_analyze_model_selection_error_and_generic_502_sanitized(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from rcannon.workflows import AnalysisService

    api_key = "sk-ui-model-secret-canary"
    token = "tok-ui-model-bearer-canary"
    raw_canary = "raw-ui-provider-message-canary"
    bad_model = "oss-gpt-120b"

    def bad_model_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": (
                        f"Invalid model name passed in model={bad_model}. "
                        f"{api_key} {raw_canary}"
                    ),
                    "type": "None",
                    "param": "None",
                    "code": "400",
                }
            },
        )

    def generic_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500,
            json={
                "error": {"message": f"provider boom {api_key} {raw_canary}"}
            },
        )

    settings = Settings(
        openai_api_key=api_key,
        openai_base_url="https://example.invalid/v1",
        openai_model=bad_model,
        rca_kubeconfig_file=Path("/tmp/fake-kubeconfig"),
        allowed_namespaces=("demo",),
        rcannon_api_token=token,
    )
    http_bad = httpx.AsyncClient(
        transport=httpx.MockTransport(bad_model_handler)
    )
    bad_service = RCAnnonService(
        settings,
        analysis_service=AnalysisService(settings, http_client=http_bad),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    bad_app = create_app(settings, service=bad_service)

    http_gen = httpx.AsyncClient(
        transport=httpx.MockTransport(generic_handler)
    )
    gen_service = RCAnnonService(
        settings,
        analysis_service=AnalysisService(settings, http_client=http_gen),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    gen_app = create_app(settings, service=gen_service)

    try:
        with caplog.at_level(logging.INFO, logger="rcannon"):
            with TestClient(bad_app, client=LOCAL_CLIENT) as client:
                resp = client.post(
                    "/ui/analyze",
                    headers=_local_headers(),
                    json={
                        "namespace": "demo",
                        "incident": "Pod failing",
                        "workflow": "optimal",
                    },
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

            with TestClient(gen_app, client=LOCAL_CLIENT) as client:
                resp = client.post(
                    "/ui/analyze",
                    headers=_local_headers(),
                    json={
                        "namespace": "demo",
                        "incident": "Pod failing",
                        "workflow": "optimal",
                    },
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
        "Browser UI request failed path=/ui/analyze status=502 "
        "reason=invalid_model duration_ms="
    ) in joined
    assert (
        "Browser UI request failed path=/ui/analyze status=502 "
        "reason=upstream_error duration_ms="
    ) in joined
    for forbidden in (api_key, token, raw_canary, bad_model, "Traceback"):
        assert forbidden not in joined


def test_ui_error_panel_assets_support_plain_language_and_safe_details(
) -> None:
    ui_pkg = files("rcannon.ui")
    html = ui_pkg.joinpath("index.html").read_text(encoding="utf-8")
    js = ui_pkg.joinpath("app.js").read_text(encoding="utf-8")
    css = ui_pkg.joinpath("styles.css").read_text(encoding="utf-8")

    # Existing error panel extended with next-step and details.
    assert 'id="error-panel"' in html
    assert 'id="error-message"' in html
    assert 'id="error-next-step"' in html
    assert '<details id="error-details"' in html
    assert "<summary>" in html
    assert 'id="error-status"' in html
    assert 'id="error-code"' in html

    # JS uses a small allowlisted mapping for model rejection, missing
    # config, common statuses, and generic fallback without raw detail
    # branches, preserves form/theme/validation, and instructs rerunning
    # the same compose up -d command with the same -f files.
    assert "invalid_model" in js
    assert "configuration_error" in js
    assert "request_failed" in js
    assert "error-next-step" in js
    assert "error-details" in js
    assert "error-status" in js
    assert "error-code" in js
    assert "form.reset(" not in js
    assert "payload.detail" not in js
    assert "CONFIG_ERROR_COPY" not in js
    assert "--force-recreate" not in js
    assert "OPENAI_MODEL" in js
    assert "docker compose up -d" in js
    assert "same -f files" in js
    assert "Enter an incident description before running analysis." in js
    assert "Select an allowlisted namespace before running analysis." in js

    # CSS styles the expandable error details using theme variables.
    assert ".error-details" in css
    assert ".error-meta" in css


def test_ui_503_error_panel_omits_next_step_and_uses_regular_weight() -> None:
    ui_pkg = files("rcannon.ui")
    html = ui_pkg.joinpath("index.html").read_text(encoding="utf-8")
    js = ui_pkg.joinpath("app.js").read_text(encoding="utf-8")
    css = ui_pkg.joinpath("styles.css").read_text(encoding="utf-8")

    # Collapsed Technical details disclosure remains intact.
    assert '<details id="error-details" class="error-details" hidden>' in html
    assert "<summary>Technical details</summary>" in html
    assert "errorDetails.open = false;" in js

    # Error cause text uses regular (non-bold) font weight.
    cause_block = css.split(".error-cause {", maxsplit=1)[1].split(
        "}", maxsplit=1
    )[0]
    assert "font-weight: 400;" in cause_block
    assert "font-weight: 600" not in cause_block

    # 503 configuration_error omits next-step copy so only the cause
    # is shown.
    assert "Update the required settings." not in js
    entry_503 = js.split("503: {", maxsplit=1)[1].split("},", maxsplit=1)[0]
    assert 'code: "configuration_error"' in entry_503
    assert 'cause: "Server configuration is missing or invalid."' in entry_503
    assert 'nextStep: ""' in entry_503
    assert "COMPOSE_RELOAD_STEP" not in entry_503
    assert "errorNextStep.hidden = true;" in js


def test_docs_cover_model_id_verification_and_compose_recreate() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    container_doc = (repo_root / "docs/container-image.md").read_text(
        encoding="utf-8"
    )
    usage_doc = (repo_root / "docs/usage.md").read_text(encoding="utf-8")
    plain_container_doc = container_doc.replace("`", "")
    troubleshooting = container_doc.split("## Troubleshooting", maxsplit=1)[1]

    assert "invalid_model" in usage_doc
    assert "502" in usage_doc
    assert "OPENAI_MODEL" in container_doc
    assert "/models" in container_doc
    assert "docker compose restart" in container_doc
    assert "same docker compose up -d command" in plain_container_doc
    assert "same -f files" in plain_container_doc
    assert "compose.local-mcp.yaml" in container_doc
    assert "--force-recreate" not in container_doc
    assert "\n  docker compose up -d\n" not in troubleshooting
    assert "\ndocker compose up -d\n" not in troubleshooting


def test_usage_docs_structure_figures_and_coding_agents() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    docs_dir = repo_root / "docs"

    assert not (docs_dir / "api.md").exists()
    usage_doc = (docs_dir / "usage.md").read_text(encoding="utf-8")

    # Interface order: Browser UI -> REST API -> Local MCP.
    browser_pos = usage_doc.index("## Browser UI")
    api_pos = usage_doc.index("## REST API")
    mcp_pos = usage_doc.index("## Local MCP")
    assert browser_pos < api_pos < mcp_pos

    # Browser UI screenshots exist and are embedded in docs/usage.md.
    for figure in (
        "figures/browser-ui-form.png",
        "figures/browser-ui-report.png",
        "figures/browser-ui-report-dark.png",
    ):
        assert figure in usage_doc
        assert (docs_dir / figure).is_file()

    # REST API section includes curl examples for core endpoints.
    api_section = usage_doc[api_pos:mcp_pos]
    assert "curl " in api_section
    for endpoint in (
        "/api/health",
        "/api/workflows",
        "/api/workflows/default",
        "/api/analyze",
    ):
        assert endpoint in api_section

    # Local MCP section links coding agents in order with OpenCode last.
    mcp_section = usage_doc[mcp_pos:]
    agent_files = (
        "coding-agents/codex.md",
        "coding-agents/claude-code.md",
        "coding-agents/antigravity.md",
        "coding-agents/mistral-vibe.md",
        "coding-agents/opencode.md",
    )
    positions = [mcp_section.index(path) for path in agent_files]
    assert positions == sorted(positions)
    for rel_path in agent_files:
        agent_doc = (docs_dir / rel_path).read_text(encoding="utf-8")
        assert "http://127.0.0.1:8000/mcp" in agent_doc

    # Cross-doc links point to usage.md instead of api.md.
    for rel_doc in (
        "README.md",
        "docs/getting-started.md",
        "docs/container-image.md",
        "docs/architecture.md",
    ):
        text = (repo_root / rel_doc).read_text(encoding="utf-8")
        assert "api.md" not in text
        assert "usage.md" in text

    # README embeds the logo and dark-mode Browser UI demo GIF.
    readme = (repo_root / "README.md").read_text(encoding="utf-8")
    assert "docs/figures/rcannon-logo.png" in readme
    assert (docs_dir / "figures/rcannon-logo.png").is_file()
    assert "docs/figures/browser-ui-demo.gif" in readme
    assert (docs_dir / "figures/browser-ui-demo.gif").is_file()


def test_ui_report_first_layout_summary_hierarchy_and_wrapping() -> None:
    settings = _settings()
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        page = client.get("/", headers={"Host": LOCAL_HOST})
        assert page.status_code == 200
        html = page.text
        css = client.get("/ui/styles.css", headers={"Host": LOCAL_HOST}).text
        js = client.get("/ui/app.js", headers={"Host": LOCAL_HOST}).text

    # Restrained header: no decorative feature badge, keep theme toggle.
    assert "Read-Only Collector" not in html
    assert 'id="theme-toggle"' in html

    # Input visible initially; compact summary hidden until success.
    assert 'id="input-panel"' in html
    assert 'id="incident-summary"' in html
    assert 'id="edit-incident-btn"' in html
    assert "Edit incident" in html
    assert 'id="summary-namespace"' in html
    assert 'id="summary-workflow"' in html
    assert 'id="summary-incident"' in html
    assert 'id="error-panel"' in html
    assert 'id="error-message"' in html

    # No repeated workflow/namespace pill badges or duplicate title.
    assert 'id="report-workflow"' not in html
    assert 'id="report-namespace"' not in html
    assert "<h3>Baseline Report</h3>" not in html

    # Distinct hierarchy classes for all five structured sections.
    for section_class in (
        "report-section-cause",
        "report-section-chain",
        "report-section-evidence",
        "report-section-remediation",
        "report-section-recovery",
    ):
        assert section_class in html
        assert f".{section_class}" in css

    # Measured line length, restrained secondary button, hidden-state
    # enforcement, responsive stacking, and non-clipping text wrapping.
    assert "[hidden]" in css
    assert "display: none !important" in css
    assert "ch;" in css
    assert ".btn-secondary" in css
    assert "@media (max-width:" in css
    assert "overflow-wrap: anywhere" in css
    assert "min-width: 0" in css

    # JS manages compact summary, Edit incident focus restoration, and
    # safe DOM text updates without unsafe sinks.
    assert "incident-summary" in js
    assert "edit-incident-btn" in js
    assert "incidentInput.focus()" in js
    assert "summaryNamespace.textContent" in js
    assert "summaryWorkflow.textContent" in js
    assert "summaryIncident.textContent" in js
    assert "innerHTML" not in js


def test_ui_incident_enter_submits_and_shift_enter_adds_newline() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    settings = _settings()
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        page = client.get("/", headers={"Host": LOCAL_HOST})
        assert page.status_code == 200
        html = page.text
        js = client.get("/ui/app.js", headers={"Host": LOCAL_HOST}).text

    # Keep the web UI clean without adding extra shortcut hint copy.
    assert "Shift+Enter" not in html
    assert "Shift + Enter" not in html

    # Plain Enter submits; Shift+Enter keeps default newline behavior.
    assert 'incidentInput.addEventListener("keydown"' in js
    assert 'event.key !== "Enter"' in js
    assert "event.shiftKey" in js
    assert "event.isComposing" in js
    assert "event.preventDefault()" in js
    assert "requestSubmit" in js

    # Document the keyboard shortcut in docs/usage.md.
    usage_doc = (repo_root / "docs/usage.md").read_text(encoding="utf-8")
    assert "Shift+Enter" in usage_doc
    assert "Enter" in usage_doc


def test_ui_workflow_labels_indicate_token_usage_and_keep_wire_values(
) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    settings = _settings(default_workflow=Workflow.OPTIMAL)
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        page = client.get("/", headers={"Host": LOCAL_HOST})
        assert page.status_code == 200
        html = page.text
        js = client.get("/ui/app.js", headers={"Host": LOCAL_HOST}).text

        # Dropdown keeps wire values while showing token-aware labels.
        assert (
            '<option value="base">'
            "Quick (Plain text \u00b7 Low tokens)</option>"
        ) in html
        assert (
            '<option value="optimal" selected>'
            "Balanced (Structured RCA \u00b7 Medium tokens)</option>"
        ) in html
        assert (
            '<option value="mas">'
            "Deep (Multi-Agent RCA \u00b7 High tokens)</option>"
        ) in html
        assert "Server default: <code>Balanced</code>." in html

        for old_label in (
            "Baseline (free text)",
            "Optimal (structured RCA)",
            "MAS (multi-agent structured RCA)",
        ):
            assert old_label not in html

        # Switching default via REST updates the friendly default hint.
        for wire_value, short_label in (
            ("base", "Quick"),
            ("mas", "Deep"),
        ):
            upd = client.put(
                "/api/workflows/default",
                headers={"Authorization": "Bearer ui-secret-bearer-token"},
                json={"workflow": wire_value},
            )
            assert upd.status_code == 200
            refreshed = client.get("/", headers={"Host": LOCAL_HOST}).text
            assert f'<option value="{wire_value}" selected>' in refreshed
            assert f"Server default: <code>{short_label}</code>." in refreshed

    # Browser JS maps wire values to short labels for summary display.
    assert 'base: "Quick"' in js
    assert 'optimal: "Balanced"' in js
    assert 'mas: "Deep"' in js
    assert "formatWorkflowLabel(data.workflow)" in js
    assert "summaryWorkflow.textContent = data.workflow;" not in js

    # Docs explain Quick/Balanced/Deep labels, wire values, and tokens.
    usage_doc = (repo_root / "docs/usage.md").read_text(encoding="utf-8")
    for expected in (
        "Quick",
        "Balanced",
        "Deep",
        "`base`",
        "`optimal`",
        "`mas`",
        "Low tokens",
        "Medium tokens",
        "High tokens",
    ):
        assert expected in usage_doc

    readme = (repo_root / "README.md").read_text(encoding="utf-8")
    for expected in ("Quick", "Balanced", "Deep"):
        assert expected in readme

    getting_started = (repo_root / "docs/getting-started.md").read_text(
        encoding="utf-8"
    )
    for expected in ("Quick", "Balanced", "Deep"):
        assert expected in getting_started


def test_ui_root_cause_diagram_assets_and_mode_gating() -> None:
    settings = _settings()
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        page = client.get("/", headers={"Host": LOCAL_HOST})
        assert page.status_code == 200
        html = page.text
        css = client.get("/ui/styles.css", headers={"Host": LOCAL_HOST}).text
        js = client.get("/ui/app.js", headers={"Host": LOCAL_HOST}).text

    # Diagram section lives at the very top of #structured-report,
    # directly above .report-section-cause, starts hidden, and preserves
    # all five structured report sections.
    structured_pos = html.index('id="structured-report"')
    diagram_pos = html.index('id="report-diagram-section"')
    cause_pos = html.index("report-section-cause")
    assert structured_pos < diagram_pos < cause_pos
    assert "report-section-diagram" in html
    assert 'id="field-diagram"' in html
    for section_class in (
        "report-section-cause",
        "report-section-chain",
        "report-section-evidence",
        "report-section-remediation",
        "report-section-recovery",
    ):
        assert section_class in html

    # JS builds visual K8s topology SVG via createElementNS +
    # textContent only (no innerHTML or external diagram libraries),
    # maps K8s kinds to /ui/icons/<stem>.svg with k8s.svg fallback,
    # sets viewBox + accessibility attrs, and hides/clears diagram when
    # topology is missing or on Quick (base) reports.
    assert "http://www.w3.org/2000/svg" in js
    assert "createElementNS" in js
    assert "tspan" in js
    assert "viewBox" in js
    assert 'setAttribute("role", "img")' in js
    assert 'setAttribute("aria-label"' in js
    assert "/ui/icons/" in js
    assert "resolveK8sIconHref" in js
    assert ': "k8s"' in js
    assert '+ ".svg"' in js
    assert "K8S_KIND_ICONS" in js
    assert "renderTopologyDiagram" in js
    assert "clearTopologyDiagram" in js
    assert "data.topology" in js
    assert "innerHTML" not in js

    # CSS styles the visual topology diagram with light/dark theme vars
    # for fault, warning, and healthy states.
    for selector in (
        ".report-section-diagram",
        ".report-diagram-frame",
        ".topology-diagram-svg",
        ".topology-node-rect",
        ".topology-node-fault",
        ".topology-node-warning",
        ".topology-node-healthy",
        ".topology-edge-fault",
        ".topology-edge-warning",
        ".topology-edge-healthy",
        ".topology-status-fault",
        ".topology-status-warning",
    ):
        assert selector in css


def test_ui_safe_markdown_report_rendering_assets_and_csp() -> None:
    settings = _settings()
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        page = client.get("/", headers={"Host": LOCAL_HOST})
        assert page.status_code == 200
        csp = page.headers["content-security-policy"]
        assert "default-src 'self'" in csp
        assert "script-src 'self'" in csp
        assert "'unsafe-inline'" not in csp

        html = page.text
        css = client.get("/ui/styles.css", headers={"Host": LOCAL_HOST}).text
        js = client.get("/ui/app.js", headers={"Host": LOCAL_HOST}).text

    # Baseline report renders into a Markdown container, not <pre>.
    assert '<div id="baseline-text" class="report-markdown"></div>' in html
    assert '<pre id="baseline-text"' not in html

    # No unsafe DOM sinks or external scripts.
    for unsafe_sink in (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        "eval(",
        "new Function",
    ):
        assert unsafe_sink not in js

    # Safe DOM Markdown helpers and strict http/https link allowlisting.
    assert "function renderMarkdown(" in js
    assert "function renderInlineMarkdown(" in js
    assert "function parseSafeHttpUrl(" in js
    assert '"http:"' in js
    assert '"https:"' in js
    assert '"noopener noreferrer"' in js
    assert '"_blank"' in js
    assert "renderMarkdown(data.report)" in js
    assert "renderInlineMarkdown(report.cause)" in js
    assert "renderInlineMarkdown(report.causal_chain)" in js
    assert "renderInlineMarkdown(report.remediation)" in js
    assert "renderInlineMarkdown(report.recovery_check)" in js
    assert "renderInlineMarkdown(String(entry))" in js

    # Theme-aware Markdown styling in styles.css.
    for selector in (
        ".report-markdown",
        ".report-markdown pre",
        ".report-markdown code",
        ".report-markdown blockquote",
        ".report-markdown ul",
        ".report-markdown ol",
        ".report-markdown a",
    ):
        assert selector in css


def test_ui_markdown_gfm_tables_and_safe_br_assets() -> None:
    ui_pkg = files("rcannon.ui")
    js = ui_pkg.joinpath("app.js").read_text(encoding="utf-8")
    css = ui_pkg.joinpath("styles.css").read_text(encoding="utf-8")

    # No unsafe DOM sinks introduced.
    for unsafe_sink in (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        "eval(",
        "new Function",
    ):
        assert unsafe_sink not in js

    # GFM pipe table parsing helpers and DOM table construction.
    assert "function splitTableRow(" in js
    assert "function parseTableAlignments(" in js
    assert "function isTableStart(" in js
    assert 'createElement("table")' in js
    assert 'createElement("thead")' in js
    assert 'createElement("tbody")' in js
    assert 'createElement("tr")' in js
    assert 'createElement("th")' in js
    assert 'createElement("td")' in js
    assert "report-table-wrap" in js

    # Safe case-insensitive <br> / <br/> / <br /> conversion in inline
    # Markdown while leaving other raw HTML as literal text.
    assert "/^<br\\s*\\/?>/i" in js
    assert 'createElement("br")' in js

    # Theme-aware table styling for light and dark modes.
    for selector in (
        ".report-table-wrap",
        ".report-markdown table",
        ".report-markdown th",
        ".report-markdown td",
    ):
        assert selector in css


def test_ui_supporting_evidence_table_and_expand_toggle_assets() -> None:
    ui_pkg = files("rcannon.ui")
    html = ui_pkg.joinpath("index.html").read_text(encoding="utf-8")
    js = ui_pkg.joinpath("app.js").read_text(encoding="utf-8")
    css = ui_pkg.joinpath("styles.css").read_text(encoding="utf-8")

    # Supporting Evidence section hosts both the 3-column table
    # container and the fallback list.
    assert 'id="field-supporting-evidence-table"' in html
    assert 'id="field-supporting-evidence"' in html

    # Safe DOM-only rendering for 3-column evidence_rows table,
    # inline Show more / Show less toggle, and fallback to
    # report.supporting_evidence.
    assert "innerHTML" not in js
    assert "data.evidence_rows" in js
    assert "renderSupportingEvidence" in js
    assert "createEvidenceExcerptCell" in js
    assert "EVIDENCE_EXCERPT_PREVIEW_LIMIT" in js
    assert '"Show more"' in js
    assert '"Show less"' in js
    assert '"aria-expanded"' in js
    assert "evidence-table" in js
    assert "evidence-type-badge" in js
    assert "evidence-expand-btn" in js
    assert "renderInlineMarkdown(String(entry))" in js

    # Light and dark theme CSS for the 3-column evidence table.
    for selector in (
        ".evidence-table-wrap",
        ".evidence-table",
        ".evidence-type-badge",
        ".evidence-resource-cell",
        ".evidence-excerpt-text",
        ".evidence-expand-btn",
    ):
        assert selector in css


def test_ui_header_logo_favicon_and_evidence_expand_threshold() -> None:
    settings = _settings()
    service = RCAnnonService(
        settings,
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector_factory(),
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(settings, service=service)
    with TestClient(app, client=LOCAL_CLIENT) as client:
        page = client.get("/", headers={"Host": LOCAL_HOST})
        assert page.status_code == 200
        html = page.text
        css = client.get("/ui/styles.css", headers={"Host": LOCAL_HOST}).text
        js = client.get("/ui/app.js", headers={"Host": LOCAL_HOST}).text

        logo = client.get("/ui/logo.png", headers={"Host": LOCAL_HOST})
        assert logo.status_code == 200
        assert logo.headers["content-type"] == "image/png"
        assert logo.headers["cache-control"] == "no-store"
        assert logo.headers["x-content-type-options"] == "nosniff"
        assert logo.content.startswith(b"\x89PNG\r\n\x1a\n")

    with TestClient(app, client=("198.51.100.10", 54321)) as remote_client:
        denied = remote_client.get(
            "/ui/logo.png", headers={"Host": LOCAL_HOST}
        )
        assert denied.status_code == 403

    assert '<link rel="icon" type="image/png" href="/ui/logo.png">' in html
    assert 'class="site-brand"' in html
    assert 'class="site-logo"' in html
    assert 'src="/ui/logo.png"' in html
    assert ".site-brand" in css
    assert ".site-logo" in css

    # Only collapse excerpts with a substantial hidden remainder and
    # keep the Show more/Show less button on its own left-aligned line.
    assert "EVIDENCE_EXCERPT_MIN_HIDDEN" in js
    btn_block = css.split(".evidence-expand-btn {", maxsplit=1)[1].split(
        "}", maxsplit=1
    )[0]
    assert "display: block;" in btn_block
    assert "margin-left" not in btn_block
