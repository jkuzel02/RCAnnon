"""Offline tests for the local FastMCP server and locality guard."""

import asyncio
from contextlib import asynccontextmanager
import json
import logging
from pathlib import Path
import socket
from typing import Any

from fastapi.testclient import TestClient
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
import httpx
import pytest
import uvicorn

from rcannon.config import Settings
from rcannon.contracts import IncidentContext, RCAReport, Workflow
from rcannon.server import create_app
from rcannon.service import RCAnnonService


def _settings(*, enable_local_mcp: bool) -> Settings:
    return Settings(
        openai_api_key="test-openai-key",
        rcannon_kubeconfig_file=Path("/tmp/fake-kubeconfig"),
        allowed_namespaces=("demo",),
        restrict_namespaces=True,
        rcannon_api_token="test-secret-token",
        enable_local_mcp=enable_local_mcp,
    )


class _StubAnalysisService:
    async def analyze(
        self,
        context: IncidentContext,
        workflow: Workflow | str | None = None,
    ) -> str | RCAReport:
        return "Baseline free-text RCA."

    async def close(self) -> None:
        return None


def _fake_collector(
    *,
    namespace: str,
    criteria: Any,
    core_api: Any,
    custom_api: Any,
) -> dict[str, list[dict[str, Any]]]:
    return {
        "manifests": [{"kind": "Pod", "name": "api-0"}],
        "events": [],
        "logs": [],
        "metrics": [],
        "checks": [],
    }


def _fake_k8s_factory(
    rcannon_kubeconfig_file: Path | None,
) -> tuple[Any, Any, Any]:
    return object(), object(), None


def test_mcp_disabled_returns_404_even_on_loopback() -> None:
    app = create_app(_settings(enable_local_mcp=False))
    with TestClient(app, client=("127.0.0.1", 12345)) as client:
        resp = client.post(
            "/mcp",
            headers={"Host": "127.0.0.1:8000"},
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )
        assert resp.status_code == 404


def test_mcp_guard_rejects_non_loopback_and_unsafe_headers() -> None:
    service = RCAnnonService(
        _settings(enable_local_mcp=True),
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector,
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(_settings(enable_local_mcp=True), service=service)

    with TestClient(app, client=("10.0.0.5", 12345)) as remote_client:
        resp = remote_client.post(
            "/mcp",
            headers={
                "Host": "127.0.0.1:8000",
                "X-Forwarded-For": "127.0.0.1",
            },
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )
        assert resp.status_code == 403

    with TestClient(app, client=("127.0.0.1", 12345)) as bad_host:
        resp = bad_host.post(
            "/mcp",
            headers={"Host": "evil.example.com"},
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )
        assert resp.status_code == 403

    with TestClient(app, client=("127.0.0.1", 12345)) as bad_origin:
        resp = bad_origin.post(
            "/mcp",
            headers={
                "Host": "localhost:8000",
                "Origin": "https://evil.example.com",
            },
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )
        assert resp.status_code == 403


def test_mcp_streamable_http_tools_and_invocation() -> None:
    service = RCAnnonService(
        _settings(enable_local_mcp=True),
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector,
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(_settings(enable_local_mcp=True), service=service)

    async def _run() -> None:
        async with app.router.lifespan_context(app):
            transport = StreamableHttpTransport(
                "http://127.0.0.1:8000/mcp",
                httpx_client_factory=lambda **kwargs: httpx.AsyncClient(
                    transport=httpx.ASGITransport(
                        app=app, client=("127.0.0.1", 12345)
                    ),
                    **kwargs,
                ),
            )
            async with Client(transport) as mcp_client:
                tools = await mcp_client.list_tools()
                names = sorted(tool.name for tool in tools)
                assert names == [
                    "analyze_incident",
                    "collect_evidence",
                    "list_workflows",
                ]
                result = await mcp_client.call_tool("list_workflows", {})
                assert "balanced" in str(result)

    asyncio.run(_run())


def test_mcp_exact_path_no_redirect_and_strict_headers() -> None:
    service = RCAnnonService(
        _settings(enable_local_mcp=True),
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector,
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(_settings(enable_local_mcp=True), service=service)

    async def _run() -> None:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(
                app=app, client=("127.0.0.1", 12345)
            )
            async with httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8000"
            ) as client:
                # Exact /mcp POST must not return 307 redirect.
                resp = await client.post(
                    "/mcp",
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                    headers={"Accept": "application/json, text/event-stream"},
                    follow_redirects=False,
                )
                assert resp.status_code != 307

                # Duplicate Host or Origin -> 403.
                dup_host = await client.post(
                    "/mcp",
                    headers=[
                        ("host", "127.0.0.1:8000"),
                        ("host", "localhost:8000"),
                    ],
                )
                assert dup_host.status_code == 403

                dup_origin = await client.post(
                    "/mcp",
                    headers=[
                        ("host", "127.0.0.1:8000"),
                        ("origin", "http://localhost"),
                        ("origin", "http://127.0.0.1"),
                    ],
                )
                assert dup_origin.status_code == 403

                # Invalid Host (query/port) and Origin -> 403.
                for bad_host in ("localhost?x=1", "localhost:99999"):
                    r = await client.post(
                        "/mcp", headers={"host": bad_host}
                    )
                    assert r.status_code == 403

                for bad_origin in (
                    "http://localhost/path",
                    "http://user@localhost",
                    "http://localhost?q=1",
                ):
                    r = await client.post(
                        "/mcp",
                        headers={
                            "host": "127.0.0.1:8000",
                            "origin": bad_origin,
                        },
                    )
                    assert r.status_code == 403

    asyncio.run(_run())


def test_mcp_all_tools_denied_namespace_and_masked_error() -> None:
    from fastmcp.exceptions import ToolError

    service = RCAnnonService(
        _settings(enable_local_mcp=True),
        analysis_service=_StubAnalysisService(),
        collector=_fake_collector,
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(_settings(enable_local_mcp=True), service=service)

    async def _run() -> None:
        async with app.router.lifespan_context(app):
            transport = StreamableHttpTransport(
                "http://127.0.0.1:8000/mcp",
                httpx_client_factory=lambda **kwargs: httpx.AsyncClient(
                    transport=httpx.ASGITransport(
                        app=app, client=("127.0.0.1", 12345)
                    ),
                    **kwargs,
                ),
            )
            async with Client(transport) as mcp_client:
                ev = await mcp_client.call_tool(
                    "collect_evidence", {"namespace": "demo"}
                )
                assert "events" in str(ev)

                rca = await mcp_client.call_tool(
                    "analyze_incident",
                    {"namespace": "demo", "incident": "Pod failing"},
                )
                assert "balanced" in str(rca)

                with pytest.raises(ToolError):
                    await mcp_client.call_tool(
                        "collect_evidence", {"namespace": "kube-system"}
                    )

    asyncio.run(_run())

    def _boom_collector(**_kwargs: Any) -> dict[str, list[Any]]:
        raise RuntimeError("secret-internal-trace")

    boom_service = RCAnnonService(
        _settings(enable_local_mcp=True),
        analysis_service=_StubAnalysisService(),
        collector=_boom_collector,
        k8s_client_factory=_fake_k8s_factory,
    )
    boom_app = create_app(
        _settings(enable_local_mcp=True), service=boom_service
    )

    async def _run_boom() -> None:
        async with boom_app.router.lifespan_context(boom_app):
            transport = StreamableHttpTransport(
                "http://127.0.0.1:8000/mcp",
                httpx_client_factory=lambda **kwargs: httpx.AsyncClient(
                    transport=httpx.ASGITransport(
                        app=boom_app, client=("127.0.0.1", 12345)
                    ),
                    **kwargs,
                ),
            )
            async with Client(transport) as mcp_client:
                with pytest.raises(ToolError) as exc_info:
                    await mcp_client.call_tool(
                        "collect_evidence", {"namespace": "demo"}
                    )
                assert "secret-internal-trace" not in str(exc_info.value)

    asyncio.run(_run_boom())


def test_mcp_reports_missing_kubeconfig_before_allowlist() -> None:
    from fastmcp.exceptions import ToolError

    settings = Settings(
        openai_api_key=None,
        rcannon_kubeconfig_file=None,
        allowed_namespaces=(),
        rcannon_api_token="rcannon-local-test",
        enable_local_mcp=True,
    )
    service = RCAnnonService(settings, collector=_fake_collector)
    app = create_app(settings, service=service)

    async def _run() -> None:
        async with app.router.lifespan_context(app):
            transport = StreamableHttpTransport(
                "http://127.0.0.1:8000/mcp",
                httpx_client_factory=lambda **kwargs: httpx.AsyncClient(
                    transport=httpx.ASGITransport(
                        app=app, client=("127.0.0.1", 12345)
                    ),
                    **kwargs,
                ),
            )
            async with Client(transport) as mcp_client:
                with pytest.raises(ToolError) as exc_info:
                    await mcp_client.call_tool(
                        "collect_evidence", {"namespace": "kube-system"}
                    )
                assert "RCANNON_KUBECONFIG_FILE is not configured." in str(
                    exc_info.value
                )

    asyncio.run(_run())


def test_enable_local_mcp_env_flag_parsing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("RCANNON_ENABLE_LOCAL_MCP", raising=False)
    assert Settings.from_env().enable_local_mcp is False
    monkeypatch.setenv("RCANNON_ENABLE_LOCAL_MCP", "true")
    assert Settings.from_env().enable_local_mcp is True
    monkeypatch.setenv("RCANNON_ENABLE_LOCAL_MCP", "false")
    assert Settings.from_env().enable_local_mcp is False


def test_mcp_logging_outcomes_guard_rejections_and_redaction(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from fastmcp.exceptions import ToolError

    incident_canary = "mcp-incident-canary"
    output_canary = "mcp-output-canary"
    raw_err_canary = "mcp-raw-secret-canary"
    bad_host = "evil-host-canary.example"
    bad_origin = "https://evil-origin-canary.example"

    class _CanaryAnalysis(_StubAnalysisService):
        async def analyze(
            self,
            context: IncidentContext,
            workflow: Workflow | str | None = None,
        ) -> str | RCAReport:
            return output_canary

    service = RCAnnonService(
        _settings(enable_local_mcp=True),
        analysis_service=_CanaryAnalysis(),
        collector=_fake_collector,
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(_settings(enable_local_mcp=True), service=service)

    def _boom_collector(**_kwargs: Any) -> dict[str, list[Any]]:
        raise RuntimeError(raw_err_canary)

    boom_service = RCAnnonService(
        _settings(enable_local_mcp=True),
        analysis_service=_CanaryAnalysis(),
        collector=_boom_collector,
        k8s_client_factory=_fake_k8s_factory,
    )
    boom_app = create_app(
        _settings(enable_local_mcp=True), service=boom_service
    )

    async def _run() -> None:
        async with app.router.lifespan_context(app):
            transport = StreamableHttpTransport(
                "http://127.0.0.1:8000/mcp",
                httpx_client_factory=lambda **kwargs: httpx.AsyncClient(
                    transport=httpx.ASGITransport(
                        app=app, client=("127.0.0.1", 12345)
                    ),
                    **kwargs,
                ),
            )
            async with Client(transport) as mcp_client:
                await mcp_client.call_tool("list_workflows", {})
                await mcp_client.call_tool(
                    "collect_evidence", {"namespace": "demo"}
                )
                await mcp_client.call_tool(
                    "analyze_incident",
                    {"namespace": "demo", "incident": incident_canary},
                )
                with pytest.raises(ToolError):
                    await mcp_client.call_tool(
                        "collect_evidence", {"namespace": "kube-system"}
                    )

        async with boom_app.router.lifespan_context(boom_app):
            transport = StreamableHttpTransport(
                "http://127.0.0.1:8000/mcp",
                httpx_client_factory=lambda **kwargs: httpx.AsyncClient(
                    transport=httpx.ASGITransport(
                        app=boom_app, client=("127.0.0.1", 12345)
                    ),
                    **kwargs,
                ),
            )
            async with Client(transport) as mcp_client:
                with pytest.raises(ToolError):
                    await mcp_client.call_tool(
                        "collect_evidence", {"namespace": "demo"}
                    )

    with caplog.at_level(logging.INFO, logger="rcannon"):
        with TestClient(app, client=("127.0.0.1", 12345)) as client:
            assert client.post(
                "/mcp", headers={"Host": bad_host}
            ).status_code == 403
            assert client.post(
                "/mcp",
                headers={"Host": "localhost:8000", "Origin": bad_origin},
            ).status_code == 403
        asyncio.run(_run())

    rcannon_records = [
        r for r in caplog.records if r.name.startswith("rcannon")
    ]
    for record in rcannon_records:
        assert record.exc_info is None
        assert record.exc_text is None
    joined = "\n".join(r.getMessage() for r in rcannon_records)

    assert "Local MCP request rejected status=403" in joined
    assert "MCP tool started tool=collect_evidence" in joined
    assert "MCP tool started tool=analyze_incident" in joined
    assert "MCP tool completed tool=list_workflows" in joined
    assert "MCP tool completed tool=collect_evidence" in joined
    assert "MCP tool completed tool=analyze_incident workflow=balanced" in (
        joined
    )
    assert "MCP tool failed tool=collect_evidence reason=namespace_denied" in (
        joined
    )
    assert (
        "MCP tool failed tool=collect_evidence reason=unexpected_error "
        "error_type=RuntimeError"
    ) in joined

    for forbidden in (
        incident_canary,
        output_canary,
        raw_err_canary,
        bad_host,
        bad_origin,
        "test-openai-key",
        "test-secret-token",
        "/tmp/fake-kubeconfig",
        "api-0",
        "Traceback",
    ):
        assert forbidden not in joined


class _WorkflowAwareStubAnalysisService:
    async def analyze(
        self,
        context: IncidentContext,
        workflow: Workflow | str | None = None,
    ) -> str | RCAReport:
        selected = (
            Workflow.BALANCED if workflow is None else Workflow(workflow)
        )
        if selected is Workflow.QUICK:
            return "Baseline free-text RCA."
        return RCAReport(
            cause=f"Synthetic {selected.value} cause for {context.incident}.",
            causal_chain="Pod startup failed -> ConfigMap key missing.",
            supporting_evidence=["Pod api-0 failed in namespace demo."],
            remediation="Add the missing ConfigMap key.",
            recovery_check="Confirm pod api-0 becomes Ready.",
        )

    async def close(self) -> None:
        return None


@asynccontextmanager
async def _run_loopback_server(app: Any):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    port = sock.getsockname()[1]
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="error",
        proxy_headers=False,
    )
    server = uvicorn.Server(config)
    server.install_signal_handlers = lambda: None
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        while not server.started:
            if task.done():
                await task
            await asyncio.sleep(0.01)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await task
        sock.close()


def _parse_tool_payload(result: Any) -> dict[str, Any]:
    if isinstance(getattr(result, "structured_content", None), dict):
        return result.structured_content
    return json.loads(result.content[0].text)


def test_mcp_disposable_loopback_http_tools_default_off_and_guards() -> None:
    from fastmcp.exceptions import ToolError

    async def _run() -> None:
        disabled_app = create_app(_settings(enable_local_mcp=False))
        async with _run_loopback_server(disabled_app) as base_url:
            async with httpx.AsyncClient(
                base_url=base_url, trust_env=False
            ) as client:
                for method in ("POST", "GET", "DELETE"):
                    resp = await client.request(method, "/mcp")
                    assert resp.status_code == 404

        service = RCAnnonService(
            _settings(enable_local_mcp=True),
            analysis_service=_WorkflowAwareStubAnalysisService(),
            collector=_fake_collector,
            k8s_client_factory=_fake_k8s_factory,
        )
        enabled_app = create_app(
            _settings(enable_local_mcp=True), service=service
        )
        async with _run_loopback_server(enabled_app) as base_url:
            mcp_url = f"{base_url}/mcp"
            transport = StreamableHttpTransport(
                mcp_url,
                httpx_client_factory=lambda **kwargs: httpx.AsyncClient(
                    trust_env=False, **kwargs
                ),
            )
            async with Client(transport) as mcp_client:
                tools = await mcp_client.list_tools()
                assert sorted(tool.name for tool in tools) == [
                    "analyze_incident",
                    "collect_evidence",
                    "list_workflows",
                ]

                workflows_payload = _parse_tool_payload(
                    await mcp_client.call_tool("list_workflows", {})
                )
                assert workflows_payload == {
                    "workflows": ["quick", "balanced", "deep"],
                    "default": "balanced",
                }

                evidence_payload = _parse_tool_payload(
                    await mcp_client.call_tool(
                        "collect_evidence", {"namespace": "demo"}
                    )
                )
                assert evidence_payload == {
                    "manifests": [{"kind": "Pod", "name": "api-0"}],
                    "events": [],
                    "logs": [],
                    "metrics": [],
                    "checks": [],
                }

                base_payload = _parse_tool_payload(
                    await mcp_client.call_tool(
                        "analyze_incident",
                        {
                            "namespace": "demo",
                            "incident": "Pod failing",
                            "workflow": "quick",
                        },
                    )
                )
                assert base_payload == {
                    "workflow": "quick",
                    "report": "Baseline free-text RCA.",
                }

                for mode in ("balanced", "deep"):
                    rca_payload = _parse_tool_payload(
                        await mcp_client.call_tool(
                            "analyze_incident",
                            {
                                "namespace": "demo",
                                "incident": "Pod failing",
                                "workflow": mode,
                            },
                        )
                    )
                    assert rca_payload["workflow"] == mode
                    report = RCAReport.model_validate(rca_payload["report"])
                    assert mode in report.cause

                with pytest.raises(ToolError):
                    await mcp_client.call_tool(
                        "analyze_incident",
                        {
                            "namespace": "kube-system",
                            "incident": "Pod failing",
                        },
                    )

                with pytest.raises(ToolError):
                    await mcp_client.call_tool(
                        "analyze_incident",
                        {
                            "namespace": "demo",
                            "incident": "Pod failing",
                            "workflow": "unknown",
                        },
                    )

            async with httpx.AsyncClient(
                base_url=base_url, trust_env=False
            ) as client:
                bad_host = await client.post(
                    "/mcp",
                    headers={"Host": "evil.example.com"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                )
                assert bad_host.status_code == 403

                for origin in (
                    "https://evil.example.com",
                    "file://localhost",
                    "null",
                ):
                    bad_origin = await client.post(
                        "/mcp",
                        headers={"Origin": origin},
                        json={
                            "jsonrpc": "2.0",
                            "id": 1,
                            "method": "tools/list",
                        },
                    )
                    assert bad_origin.status_code == 403

                ok_origin = await client.post(
                    "/mcp",
                    headers={
                        "Origin": "http://localhost:3000",
                        "Accept": "application/json, text/event-stream",
                    },
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "initialize",
                        "params": {
                            "protocolVersion": "2025-03-26",
                            "capabilities": {},
                            "clientInfo": {
                                "name": "rcannon-test",
                                "version": "0.1.0",
                            },
                        },
                    },
                )
                assert ok_origin.status_code == 200

    asyncio.run(_run())


def test_mcp_guard_ipv6_missing_host_and_analyze_masked_error() -> None:
    from fastmcp.exceptions import ToolError

    class _BoomAnalysisService(_StubAnalysisService):
        async def analyze(
            self,
            context: IncidentContext,
            workflow: Workflow | str | None = None,
        ) -> str | RCAReport:
            raise RuntimeError("secret-analysis-trace")

    service = RCAnnonService(
        _settings(enable_local_mcp=True),
        analysis_service=_BoomAnalysisService(),
        collector=_fake_collector,
        k8s_client_factory=_fake_k8s_factory,
    )
    app = create_app(_settings(enable_local_mcp=True), service=service)

    with TestClient(app, client=("2001:db8::1", 12345)) as remote_v6:
        resp = remote_v6.post(
            "/mcp",
            headers={"Host": "[::1]:8000"},
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )
        assert resp.status_code == 403

    async def _run() -> None:
        async with app.router.lifespan_context(app):
            # Missing Host header must be rejected with 403.
            statuses: list[int] = []

            async def _receive() -> dict[str, Any]:
                return {
                    "type": "http.request",
                    "body": b"",
                    "more_body": False,
                }

            async def _send(message: dict[str, Any]) -> None:
                if message["type"] == "http.response.start":
                    statuses.append(message["status"])

            await app(
                {
                    "type": "http",
                    "asgi": {"version": "3.0"},
                    "http_version": "1.1",
                    "method": "POST",
                    "scheme": "http",
                    "path": "/mcp",
                    "raw_path": b"/mcp",
                    "query_string": b"",
                    "headers": [],
                    "client": ("127.0.0.1", 12345),
                    "server": ("127.0.0.1", 8000),
                },
                _receive,
                _send,
            )
            assert statuses == [403]

            # IPv6 loopback client with [::1] Host is accepted, and
            # unexpected analyze_incident errors are masked.
            transport = StreamableHttpTransport(
                "http://[::1]:8000/mcp",
                httpx_client_factory=lambda **kwargs: httpx.AsyncClient(
                    transport=httpx.ASGITransport(
                        app=app, client=("::1", 12345)
                    ),
                    **kwargs,
                ),
            )
            async with Client(transport) as mcp_client:
                with pytest.raises(ToolError) as exc_info:
                    await mcp_client.call_tool(
                        "analyze_incident",
                        {"namespace": "demo", "incident": "Pod failing"},
                    )
                assert "secret-analysis-trace" not in str(exc_info.value)

    asyncio.run(_run())


def test_mcp_analyze_model_selection_and_generic_error_sanitized(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from fastmcp.exceptions import ToolError

    from rcannon.workflows import (
        WorkflowExecutionError,
        WorkflowModelSelectionError,
    )

    raw_canary = "mcp-raw-provider-canary"

    class _ModelRejectedAnalysis(_StubAnalysisService):
        async def analyze(
            self,
            context: IncidentContext,
            workflow: Workflow | str | None = None,
        ) -> str | RCAReport:
            raise WorkflowModelSelectionError(
                "The configured OPENAI_MODEL was rejected by the model "
                "provider."
            )

    class _GenericFailedAnalysis(_StubAnalysisService):
        async def analyze(
            self,
            context: IncidentContext,
            workflow: Workflow | str | None = None,
        ) -> str | RCAReport:
            raise WorkflowExecutionError(raw_canary)

    bad_service = RCAnnonService(
        _settings(enable_local_mcp=True),
        analysis_service=_ModelRejectedAnalysis(),
        collector=_fake_collector,
        k8s_client_factory=_fake_k8s_factory,
    )
    bad_app = create_app(_settings(enable_local_mcp=True), service=bad_service)

    gen_service = RCAnnonService(
        _settings(enable_local_mcp=True),
        analysis_service=_GenericFailedAnalysis(),
        collector=_fake_collector,
        k8s_client_factory=_fake_k8s_factory,
    )
    gen_app = create_app(_settings(enable_local_mcp=True), service=gen_service)

    async def _run() -> None:
        async with bad_app.router.lifespan_context(bad_app):
            transport = StreamableHttpTransport(
                "http://127.0.0.1:8000/mcp",
                httpx_client_factory=lambda **kwargs: httpx.AsyncClient(
                    transport=httpx.ASGITransport(
                        app=bad_app, client=("127.0.0.1", 12345)
                    ),
                    **kwargs,
                ),
            )
            async with Client(transport) as mcp_client:
                with pytest.raises(ToolError) as exc_info:
                    await mcp_client.call_tool(
                        "analyze_incident",
                        {"namespace": "demo", "incident": "Pod failing"},
                    )
                assert "OPENAI_MODEL" in str(exc_info.value)
                assert "docker compose up -d" in str(exc_info.value)
                assert "same -f files" in str(exc_info.value)
                assert "--force-recreate" not in str(exc_info.value)
                assert raw_canary not in str(exc_info.value)

        async with gen_app.router.lifespan_context(gen_app):
            transport = StreamableHttpTransport(
                "http://127.0.0.1:8000/mcp",
                httpx_client_factory=lambda **kwargs: httpx.AsyncClient(
                    transport=httpx.ASGITransport(
                        app=gen_app, client=("127.0.0.1", 12345)
                    ),
                    **kwargs,
                ),
            )
            async with Client(transport) as mcp_client:
                with pytest.raises(ToolError) as exc_info:
                    await mcp_client.call_tool(
                        "analyze_incident",
                        {"namespace": "demo", "incident": "Pod failing"},
                    )
                assert "RCA model analysis failed." in str(exc_info.value)
                assert raw_canary not in str(exc_info.value)

    with caplog.at_level(logging.INFO, logger="rcannon"):
        asyncio.run(_run())

    joined = "\n".join(
        r.getMessage() for r in caplog.records if r.name.startswith("rcannon")
    )
    assert "MCP tool failed tool=analyze_incident reason=invalid_model" in (
        joined
    )
    assert "MCP tool failed tool=analyze_incident reason=upstream_error" in (
        joined
    )
    assert raw_canary not in joined
