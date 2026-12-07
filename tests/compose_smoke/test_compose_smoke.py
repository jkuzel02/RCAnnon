"""Offline tests for Compose smoke runner and mock upstream fixture."""

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from typing import Any

import httpx
import pytest

from rcannon.config import Settings
from rcannon.contracts import RCAReport, Workflow
from rcannon.service import RCAnnonService
from .mock_upstream import (
    DEFAULT_CANARY,
    create_mock_upstream_server,
    write_mock_kubeconfig,
)
from .runner import (
    DEFAULT_UI_ANALYZE_PATH,
    _build_parser,
    check_container_logs,
    check_mcp_disabled,
    check_rest_default,
    check_ui_all_modes,
    check_ui_cross_origin_rejected,
    check_ui_get,
    check_ui_missing_kubeconfig,
)


def _start_stub_server(handler_cls: type[BaseHTTPRequestHandler]):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def test_mock_upstream_serves_k8s_and_all_openai_modes_with_redaction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    server = create_mock_upstream_server(
        host="127.0.0.1",
        port=0,
        canary=DEFAULT_CANARY,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{server.server_port}"
        kubeconfig_path = tmp_path / "mock-kubeconfig.yaml"
        write_mock_kubeconfig(kubeconfig_path, server_url=base_url)

        settings = Settings(
            openai_api_key="sk-mock-smoke-key",
            openai_base_url=f"{base_url}/v1",
            openai_model="mock-model",
            rcannon_kubeconfig_file=kubeconfig_path,
            allowed_namespaces=("demo",),
            rcannon_api_token="tok-mock-smoke",
            enable_local_mcp=False,
        )
        service = RCAnnonService(settings)

        async def _run_all() -> tuple[Any, Any, Any]:
            try:
                base_res = await service.analyze(
                    namespace="demo",
                    incident="Invoice worker pod fails to start",
                    workflow=Workflow.QUICK,
                )
                opt_res = await service.analyze(
                    namespace="demo",
                    incident="Invoice worker pod fails to start",
                    workflow=Workflow.BALANCED,
                )
                mas_res = await service.analyze(
                    namespace="demo",
                    incident="Invoice worker pod fails to start",
                    workflow=Workflow.DEEP,
                )
                return base_res, opt_res, mas_res
            finally:
                await service.close()

        (base_wf, base_report), (opt_wf, opt_report), (mas_wf, mas_report) = (
            asyncio.run(_run_all())
        )

        assert base_wf == Workflow.QUICK
        assert isinstance(base_report, str)
        assert "invoice-settings" in base_report
        assert DEFAULT_CANARY not in base_report

        assert opt_wf == Workflow.BALANCED
        assert isinstance(opt_report, RCAReport)
        assert "invoice-settings" in opt_report.cause.lower()

        assert mas_wf == Workflow.DEEP
        assert isinstance(mas_report, RCAReport)
        assert "invoice-settings" in mas_report.cause.lower()

        with httpx.Client(trust_env=False, timeout=5.0) as client:
            stats = client.get(f"{base_url}/stats").json()
        assert stats["canary_leaked"] is False
        assert stats["openai_roles"]["quick"] >= 1
        assert stats["openai_roles"]["balanced"] >= 1
        assert stats["openai_roles"]["mas_configuration"] >= 1
        assert stats["openai_roles"]["mas_networking"] >= 1
        assert stats["openai_roles"]["mas_events"] >= 1
        assert stats["openai_roles"]["mas_telemetry"] >= 1
        assert stats["openai_roles"]["mas_synthesizer"] >= 1
        assert stats["mas_synthesizer_agents"] == [
            "configuration",
            "networking",
            "events",
            "telemetry",
        ]
        for resource in (
            "pods",
            "configmaps",
            "services",
            "events",
            "logs",
            "metrics",
        ):
            assert stats["k8s_reads"][resource] >= 3
    finally:
        server.shutdown()
        server.server_close()


def test_smoke_checks_ui_get_and_rejects_leaked_secrets() -> None:
    response_state: dict[str, Any] = {
        "status": 200,
        "content_type": "text/html; charset=utf-8",
        "body": (
            "<!doctype html><html><body><form>RCAnnon</form></body></html>"
        ),
    }

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            raw = response_state["body"].encode("utf-8")
            self.send_response(response_state["status"])
            self.send_header("Content-Type", response_state["content_type"])
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format: str, *args: Any) -> None:
            return None

    server, _ = _start_stub_server(_Handler)
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        check_ui_get(
            url,
            forbidden_secrets=("tok-secret-123", "sk-secret-456"),
        )

        response_state["body"] = "<html><body>tok-secret-123</body></html>"
        with pytest.raises(AssertionError, match="secret"):
            check_ui_get(
                url,
                forbidden_secrets=("tok-secret-123", "sk-secret-456"),
            )

        response_state["body"] = '{"detail": "Not Found"}'
        response_state["status"] = 404
        response_state["content_type"] = "application/json"
        with pytest.raises(AssertionError, match="GET /"):
            check_ui_get(
                url,
                forbidden_secrets=("tok-secret-123",),
            )
    finally:
        server.shutdown()
        server.server_close()


def test_smoke_checks_ui_submit_missing_kubeconfig_and_all_modes() -> None:
    mode_state: dict[str, Any] = {
        "missing_kubeconfig": True,
        "enforce_origin": True,
    }
    seen_auth_headers: list[str | None] = []
    seen_origins: list[str | None] = []
    seen_paths: list[str] = []

    class _Handler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, data: dict[str, Any]) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            seen_paths.append(self.path)
            seen_auth_headers.append(self.headers.get("Authorization"))
            origin = self.headers.get("Origin")
            seen_origins.append(origin)
            expected_origin = f"http://127.0.0.1:{self.server.server_port}"
            if self.path != "/ui/analyze":
                self._send_json(404, {"detail": "Not Found"})
                return
            if mode_state["enforce_origin"] and origin != expected_origin:
                self._send_json(
                    403, {"detail": "Cross-origin request rejected."}
                )
                return
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if mode_state["missing_kubeconfig"]:
                self._send_json(
                    503,
                    {"detail": "RCANNON_KUBECONFIG_FILE is not configured."},
                )
                return
            workflow = payload["workflow"]
            if workflow == "quick":
                report: Any = (
                    "ConfigMap invoice-settings is missing key "
                    "invoice-layout."
                )
            else:
                report = {
                    "cause": "Missing ConfigMap key in invoice-settings",
                    "causal_chain": "Missing key -> pod fails to start",
                    "supporting_evidence": ["Event FailedMount"],
                    "remediation": "Add invoice-layout key",
                    "recovery_check": "Pod becomes Ready",
                }
            self._send_json(200, {"workflow": workflow, "report": report})

        def log_message(self, format: str, *args: Any) -> None:
            return None

    server, _ = _start_stub_server(_Handler)
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        check_ui_cross_origin_rejected(
            url,
            namespace="demo",
            forbidden_secrets=("tok-secret-123",),
        )
        check_ui_missing_kubeconfig(
            f"{url}/",
            namespace="demo",
            forbidden_secrets=("tok-secret-123",),
        )
        mode_state["missing_kubeconfig"] = False
        check_ui_all_modes(
            url,
            namespace="demo",
            forbidden_secrets=("tok-secret-123",),
        )
        assert seen_paths == ["/ui/analyze"] * 5
        assert all(header is None for header in seen_auth_headers)
        assert seen_origins == [
            "https://evil.example",
            url,
            url,
            url,
            url,
        ]

        mode_state["enforce_origin"] = False
        with pytest.raises(AssertionError, match="403"):
            check_ui_cross_origin_rejected(
                url,
                namespace="demo",
                forbidden_secrets=("tok-secret-123",),
            )
    finally:
        server.shutdown()
        server.server_close()


def test_smoke_runner_defaults_ui_analyze_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("RCANNON_SMOKE_UI_ANALYZE_PATH", raising=False)
    assert DEFAULT_UI_ANALYZE_PATH == "/ui/analyze"
    assert _build_parser().parse_args(["default"]).ui_analyze_path == (
        "/ui/analyze"
    )
    assert _build_parser().parse_args(["mock-all-modes"]).ui_analyze_path == (
        "/ui/analyze"
    )

    monkeypatch.setenv("RCANNON_SMOKE_UI_ANALYZE_PATH", "")
    assert _build_parser().parse_args(["default"]).ui_analyze_path == (
        "/ui/analyze"
    )

    monkeypatch.setenv("RCANNON_SMOKE_UI_ANALYZE_PATH", "/custom/analyze")
    assert _build_parser().parse_args(["default"]).ui_analyze_path == (
        "/custom/analyze"
    )


def test_smoke_checks_rest_and_disabled_mcp() -> None:
    token = "tok-smoke-rest"

    class _Handler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, data: dict[str, Any]) -> None:
            raw = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path == "/mcp":
                self._send_json(404, {"detail": "Not Found"})
                return
            auth = self.headers.get("Authorization")
            if auth != f"Bearer {token}":
                self._send_json(401, {"detail": "Unauthorized."})
                return
            if self.path == "/api/health":
                self._send_json(200, {"status": "ok"})
            elif self.path == "/api/workflows":
                self._send_json(
                    200,
                    {
                        "workflows": ["quick", "balanced", "deep"],
                        "default": "balanced",
                    },
                )
            else:
                self._send_json(404, {"detail": "Not Found"})

        def do_POST(self) -> None:
            if self.path == "/mcp":
                self._send_json(404, {"detail": "Not Found"})
                return
            auth = self.headers.get("Authorization")
            if auth != f"Bearer {token}":
                self._send_json(401, {"detail": "Unauthorized."})
                return
            if self.path == "/api/analyze":
                self._send_json(
                    503,
                    {"detail": "RCANNON_KUBECONFIG_FILE is not configured."},
                )
            else:
                self._send_json(404, {"detail": "Not Found"})

        def log_message(self, format: str, *args: Any) -> None:
            return None

    server, _ = _start_stub_server(_Handler)
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        check_rest_default(url, token=token, namespace="demo")
        check_mcp_disabled(url)
    finally:
        server.shutdown()
        server.server_close()


def test_smoke_checks_container_log_timestamps_and_sanitization() -> None:
    valid_logs = "\n".join(
        [
            "2026-12-05T21:26:10.001Z INFO:     Started server process [1]",
            (
                "2026-12-05T21:26:10.010Z INFO rcannon.server: "
                "RCAnnon service started default_workflow=balanced"
            ),
            (
                "2026-12-05T21:26:10.020Z INFO:     "
                "Application startup complete."
            ),
            (
                "2026-12-05T21:26:10.100Z INFO:     "
                '127.0.0.1:54321 - "GET /api/health HTTP/1.1" 200 OK'
            ),
        ]
    )
    check_container_logs(
        valid_logs,
        forbidden_secrets=("tok-secret-123", "sk-secret-456"),
    )

    missing_runtime_ts = valid_logs.replace(
        "2026-12-05T21:26:10.020Z INFO:     Application startup complete.",
        "INFO:     Application startup complete.",
    )
    with pytest.raises(AssertionError, match="Uvicorn runtime"):
        check_container_logs(missing_runtime_ts)

    missing_access_ts = valid_logs.replace(
        "2026-12-05T21:26:10.100Z INFO:     ",
        "INFO:     ",
    )
    with pytest.raises(AssertionError, match="Uvicorn access"):
        check_container_logs(missing_access_ts)

    missing_rcannon_ts = valid_logs.replace(
        "2026-12-05T21:26:10.010Z INFO rcannon.server: ",
        "INFO rcannon.server: ",
    )
    with pytest.raises(AssertionError, match="RCAnnon"):
        check_container_logs(missing_rcannon_ts)

    duplicate_rcannon = (
        valid_logs
        + "\n2026-12-05T21:26:10.011Z INFO rcannon.server: "
        "RCAnnon service started default_workflow=balanced"
    )
    with pytest.raises(AssertionError, match="duplicate"):
        check_container_logs(duplicate_rcannon)

    leaked = valid_logs + "\n2026-12-05T21:26:10.200Z tok-secret-123"
    with pytest.raises(AssertionError, match="secret"):
        check_container_logs(leaked, forbidden_secrets=("tok-secret-123",))
