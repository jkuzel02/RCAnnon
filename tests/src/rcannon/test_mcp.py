"""Offline tests for the local FastMCP server and locality guard."""

import asyncio
import logging
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
import httpx
import pytest

from rcannon.config import Settings
from rcannon.contracts import IncidentContext, RCAReport, Workflow
from rcannon.server import create_app
from rcannon.service import RCAnnonService


def _settings(*, enable_local_mcp: bool) -> Settings:
    return Settings(
        openai_api_key="test-openai-key",
        rca_kubeconfig_file=Path("/tmp/fake-kubeconfig"),
        allowed_namespaces=("demo",),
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
    rca_kubeconfig_file: Path | None,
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
                assert "optimal" in str(result)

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
                assert "optimal" in str(rca)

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
        rca_kubeconfig_file=None,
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
                assert "RCA_KUBECONFIG_FILE is not configured." in str(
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
    assert "MCP tool completed tool=list_workflows" in joined
    assert "MCP tool completed tool=collect_evidence" in joined
    assert "MCP tool completed tool=analyze_incident workflow=optimal" in (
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
