"""Offline Compose smoke runner for UI, REST, mock RCA, and MCP."""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Sequence
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any
from urllib.parse import urlsplit

from fastmcp import Client
import httpx

from rcannon.contracts import RCAReport
from .mock_upstream import DEFAULT_CANARY, write_mock_kubeconfig


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_UI_ANALYZE_PATH = "/ui/analyze"
CROSS_ORIGIN_HEADER = "https://evil.example"
DEFAULT_TOKEN = "rcannon-ci-smoke-token"
DEFAULT_OPENAI_KEY = "sk-dummy-ci-smoke"
DEFAULT_NAMESPACE = "demo"
DEFAULT_INCIDENT = "Invoice worker pod fails to start"
_UTC_ISO_TS_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z "
)


def _origin_for_base_url(base_url: str) -> str:
    parsed = urlsplit(base_url)
    if not parsed.scheme or not parsed.netloc:
        raise ValueError(
            f"Invalid base_url for Origin header: {base_url!r}."
        )
    return f"{parsed.scheme}://{parsed.netloc}"


def _assert_no_secrets(text: str, forbidden: Sequence[str]) -> None:
    for secret in forbidden:
        if secret and secret in text:
            raise AssertionError("Response leaked a forbidden secret value.")


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _http_client(*, timeout: float = 10.0) -> httpx.Client:
    return httpx.Client(trust_env=False, timeout=timeout)


def _wait_for_http(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout_seconds: float = 30.0,
) -> None:
    deadline = time.monotonic() + timeout_seconds
    last_error = "no response"
    with _http_client(timeout=2.0) as client:
        while time.monotonic() < deadline:
            try:
                resp = client.get(url, headers=headers)
                if resp.status_code == 200:
                    return
                last_error = f"HTTP {resp.status_code}"
            except httpx.HTTPError as exc:
                last_error = type(exc).__name__
            time.sleep(0.5)
    raise AssertionError(
        f"Timed out waiting for {url} (last status: {last_error})."
    )


def check_ui_get(
    base_url: str,
    *,
    forbidden_secrets: Sequence[str] = (),
) -> None:
    """Verify GET / serves Web UI HTML without leaking secrets."""
    with _http_client(timeout=5.0) as client:
        resp = client.get(f"{base_url}/", follow_redirects=False)
    if resp.status_code != 200:
        raise AssertionError(
            f"GET / returned HTTP {resp.status_code}; expected 200 HTML UI."
        )
    content_type = resp.headers.get("content-type", "").lower()
    if "text/html" not in content_type:
        raise AssertionError(
            f"GET / returned Content-Type {content_type!r}; "
            "expected text/html."
        )
    body_lower = resp.text.lower()
    if "<html" not in body_lower and "<!doctype html" not in body_lower:
        raise AssertionError("GET / did not return an HTML document.")
    _assert_no_secrets(resp.text, forbidden_secrets)


def check_ui_cross_origin_rejected(
    base_url: str,
    *,
    ui_analyze_path: str = DEFAULT_UI_ANALYZE_PATH,
    namespace: str = DEFAULT_NAMESPACE,
    forbidden_secrets: Sequence[str] = (),
    cross_origin: str = CROSS_ORIGIN_HEADER,
) -> None:
    """Verify cross-origin UI submit is rejected (403)."""
    url = f"{base_url.rstrip('/')}{ui_analyze_path}"
    with _http_client(timeout=10.0) as client:
        resp = client.post(
            url,
            headers={"Origin": cross_origin},
            json={
                "namespace": namespace,
                "incident": DEFAULT_INCIDENT,
                "workflow": "balanced",
            },
        )
    _assert_no_secrets(resp.text, forbidden_secrets)
    if resp.status_code != 403:
        raise AssertionError(
            f"Cross-origin POST {ui_analyze_path} returned "
            f"HTTP {resp.status_code}; expected 403."
        )


def check_ui_missing_kubeconfig(
    base_url: str,
    *,
    ui_analyze_path: str = DEFAULT_UI_ANALYZE_PATH,
    namespace: str = DEFAULT_NAMESPACE,
    forbidden_secrets: Sequence[str] = (),
) -> None:
    """Verify same-origin UI submit reports missing kubeconfig (503)."""
    origin = _origin_for_base_url(base_url)
    url = f"{base_url.rstrip('/')}{ui_analyze_path}"
    with _http_client(timeout=10.0) as client:
        resp = client.post(
            url,
            headers={"Origin": origin},
            json={
                "namespace": namespace,
                "incident": DEFAULT_INCIDENT,
                "workflow": "balanced",
            },
        )
    _assert_no_secrets(resp.text, forbidden_secrets)
    if resp.status_code != 503:
        raise AssertionError(
            f"POST {ui_analyze_path} without kubeconfig returned "
            f"HTTP {resp.status_code}; expected 503."
        )
    detail = str(resp.json().get("detail", ""))
    if "RCANNON_KUBECONFIG_FILE" not in detail:
        raise AssertionError(
            f"POST {ui_analyze_path} missing kubeconfig detail was "
            f"{detail!r}."
        )


def check_ui_all_modes(
    base_url: str,
    *,
    ui_analyze_path: str = DEFAULT_UI_ANALYZE_PATH,
    namespace: str = DEFAULT_NAMESPACE,
    forbidden_secrets: Sequence[str] = (),
) -> None:
    """Verify same-origin UI submit works for base, optimal, and mas."""
    origin = _origin_for_base_url(base_url)
    url = f"{base_url.rstrip('/')}{ui_analyze_path}"
    with _http_client(timeout=30.0) as client:
        for workflow in ("quick", "balanced", "deep"):
            resp = client.post(
                url,
                headers={"Origin": origin},
                json={
                    "namespace": namespace,
                    "incident": DEFAULT_INCIDENT,
                    "workflow": workflow,
                },
            )
            _assert_no_secrets(resp.text, forbidden_secrets)
            if resp.status_code != 200:
                raise AssertionError(
                    f"POST {ui_analyze_path} ({workflow}) returned "
                    f"HTTP {resp.status_code}."
                )
            _validate_analyze_payload(
                resp.json(),
                expected_workflow=workflow,
                forbidden_secrets=forbidden_secrets,
            )


def check_rest_default(
    base_url: str,
    *,
    token: str,
    namespace: str = DEFAULT_NAMESPACE,
    expect_missing_kubeconfig: bool = True,
) -> None:
    """Verify REST auth, health, workflows, and missing kubeconfig."""
    with _http_client(timeout=10.0) as client:
        unauth = client.get(f"{base_url}/api/health")
        if unauth.status_code != 401:
            raise AssertionError(
                f"GET /api/health without token returned "
                f"{unauth.status_code}; expected 401."
            )

        wrong = client.get(
            f"{base_url}/api/health",
            headers={"Authorization": "Bearer wrong-token"},
        )
        if wrong.status_code != 401:
            raise AssertionError(
                f"GET /api/health with wrong token returned "
                f"{wrong.status_code}; expected 401."
            )

        headers = {"Authorization": f"Bearer {token}"}
        health = client.get(f"{base_url}/api/health", headers=headers)
        if health.status_code != 200 or health.json() != {"status": "ok"}:
            raise AssertionError(
                f"GET /api/health returned {health.status_code} "
                f"{health.text!r}."
            )

        workflows = client.get(f"{base_url}/api/workflows", headers=headers)
        if workflows.status_code != 200:
            raise AssertionError(
                f"GET /api/workflows returned {workflows.status_code}."
            )
        wf_body = workflows.json()
        if wf_body.get("workflows") != ["quick", "balanced", "deep"]:
            raise AssertionError(f"Unexpected workflows list: {wf_body!r}.")

        if expect_missing_kubeconfig:
            analyze = client.post(
                f"{base_url}/api/analyze",
                headers=headers,
                json={
                    "namespace": namespace,
                    "incident": DEFAULT_INCIDENT,
                    "workflow": "balanced",
                },
            )
            if analyze.status_code != 503:
                raise AssertionError(
                    "POST /api/analyze without kubeconfig returned "
                    f"{analyze.status_code}; expected 503."
                )
            detail = str(analyze.json().get("detail", ""))
            if "RCANNON_KUBECONFIG_FILE is not configured." not in detail:
                raise AssertionError(
                    f"Unexpected missing-kubeconfig detail: {detail!r}."
                )


def check_mcp_disabled(base_url: str) -> None:
    """Verify /mcp is disabled (404) on default Compose deployment."""
    with _http_client(timeout=5.0) as client:
        for method in ("GET", "POST"):
            resp = client.request(method, f"{base_url}/mcp")
            if resp.status_code != 404:
                raise AssertionError(
                    f"{method} /mcp returned {resp.status_code}; expected "
                    "404 when local MCP is disabled."
                )


def _validate_analyze_payload(
    data: dict[str, Any],
    *,
    expected_workflow: str,
    forbidden_secrets: Sequence[str],
) -> None:
    if data.get("workflow") != expected_workflow:
        raise AssertionError(
            f"Expected workflow {expected_workflow!r}, got "
            f"{data.get('workflow')!r}."
        )
    report = data.get("report")
    _assert_no_secrets(str(report), forbidden_secrets)
    if expected_workflow == "quick":
        if not isinstance(report, str) or not report.strip():
            raise AssertionError("Baseline report must be non-empty text.")
        if "invoice-settings" not in report.lower():
            raise AssertionError(
                "Baseline report did not mention expected fixture evidence."
            )
        return

    validated = RCAReport.model_validate(report)
    if "invoice-settings" not in validated.cause.lower():
        raise AssertionError(
            f"{expected_workflow} report cause did not mention "
            "invoice-settings."
        )


def check_rest_all_modes(
    base_url: str,
    *,
    token: str,
    namespace: str = DEFAULT_NAMESPACE,
    forbidden_secrets: Sequence[str] = (),
) -> None:
    """Verify namespace denial and base, optimal, and mas via REST."""
    headers = {"Authorization": f"Bearer {token}"}
    with _http_client(timeout=30.0) as client:
        denied = client.post(
            f"{base_url}/api/analyze",
            headers=headers,
            json={
                "namespace": "kube-system",
                "incident": DEFAULT_INCIDENT,
                "workflow": "balanced",
            },
        )
        if denied.status_code != 403:
            raise AssertionError(
                f"Non-allowlisted namespace returned {denied.status_code}; "
                "expected 403."
            )

        for workflow in ("quick", "balanced", "deep"):
            resp = client.post(
                f"{base_url}/api/analyze",
                headers=headers,
                json={
                    "namespace": namespace,
                    "incident": DEFAULT_INCIDENT,
                    "workflow": workflow,
                },
            )
            _assert_no_secrets(resp.text, forbidden_secrets)
            if resp.status_code != 200:
                raise AssertionError(
                    f"POST /api/analyze ({workflow}) returned "
                    f"{resp.status_code}: {resp.text}"
                )
            _validate_analyze_payload(
                resp.json(),
                expected_workflow=workflow,
                forbidden_secrets=forbidden_secrets,
            )


def check_local_mcp_enabled(base_url: str) -> None:
    """Verify loopback Streamable HTTP /mcp tools on local overlay."""
    async def _run() -> None:
        async with Client(f"{base_url}/mcp") as client:
            tools = await client.list_tools()
            names = sorted(tool.name for tool in tools)
            expected = [
                "analyze_incident",
                "collect_evidence",
                "list_workflows",
            ]
            if names != expected:
                raise AssertionError(
                    f"Unexpected MCP tools: {names!r}; expected {expected!r}."
                )
            result = await client.call_tool("list_workflows", {})
            rendered = str(result)
            for wf in ("quick", "balanced", "deep"):
                if wf not in rendered:
                    raise AssertionError(
                        f"MCP list_workflows output missing {wf!r}: "
                        f"{rendered!r}."
                    )

    asyncio.run(_run())


def check_container_logs(
    log_text: str,
    *,
    forbidden_secrets: Sequence[str] = (),
) -> None:
    """Verify UTC ISO 8601 Z timestamps and sanitization in logs."""
    _assert_no_secrets(log_text, forbidden_secrets)
    lines = [line for line in log_text.splitlines() if line.strip()]

    runtime_lines = [
        line for line in lines if "Application startup complete." in line
    ]
    if not runtime_lines or not all(
        _UTC_ISO_TS_RE.match(line) for line in runtime_lines
    ):
        raise AssertionError(
            "Expected UTC ISO 8601 Z timestamp on Uvicorn runtime logs."
        )

    access_lines = [
        line for line in lines if '"GET /api/health HTTP/' in line
    ]
    if not access_lines or not all(
        _UTC_ISO_TS_RE.match(line) for line in access_lines
    ):
        raise AssertionError(
            "Expected UTC ISO 8601 Z timestamp on Uvicorn access logs."
        )

    rcannon_started = [
        line for line in lines if "RCAnnon service started" in line
    ]
    if len(rcannon_started) > 1:
        raise AssertionError(
            "Detected duplicate RCAnnon startup log lines in container logs."
        )
    if not rcannon_started or not all(
        _UTC_ISO_TS_RE.match(line) for line in rcannon_started
    ):
        raise AssertionError(
            "Expected UTC ISO 8601 Z timestamp on RCAnnon operational logs."
        )


def _capture_service_logs(
    compose_files: Sequence[Path],
    service: str,
    *,
    env: dict[str, str],
) -> str:
    result = subprocess.run(
        _compose_cmd(
            compose_files, "logs", "--no-color", "--no-log-prefix", service
        ),
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout + result.stderr


def _compose_cmd(
    compose_files: Sequence[Path],
    *args: str,
) -> list[str]:
    cmd = ["docker", "compose", "--env-file", "/dev/null"]
    for path in compose_files:
        cmd.extend(["-f", str(path)])
    cmd.extend(args)
    return cmd


def _run_compose(
    compose_files: Sequence[Path],
    *args: str,
    env: dict[str, str],
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        _compose_cmd(compose_files, *args),
        cwd=REPO_ROOT,
        env=env,
        text=True,
        check=check,
    )


def _base_compose_env(
    *,
    token: str = DEFAULT_TOKEN,
    openai_key: str = DEFAULT_OPENAI_KEY,
    namespaces: str = DEFAULT_NAMESPACE,
    kubeconfig: Path | None = None,
    openai_base_url: str | None = None,
    openai_model: str | None = None,
) -> dict[str, str]:
    env = os.environ.copy()
    for key in (
        "OPENAI_API_KEY",
        "OPENAI_BASE_URL",
        "OPENAI_MODEL",
        "RCANNON_API_TOKEN",
        "RCANNON_RESTRICT_NAMESPACES",
        "RCANNON_ALLOWED_NAMESPACES",
        "RCANNON_DEFAULT_WORKFLOW",
        "RCANNON_ENABLE_LOCAL_MCP",
        "RCANNON_KUBECONFIG_FILE",
        "RCANNON_UID",
        "RCANNON_GID",
    ):
        env.pop(key, None)

    env["OPENAI_API_KEY"] = openai_key
    env["RCANNON_API_TOKEN"] = token
    env["RCANNON_RESTRICT_NAMESPACES"] = "true"
    env["RCANNON_ALLOWED_NAMESPACES"] = namespaces
    if kubeconfig is not None:
        env["RCANNON_KUBECONFIG_FILE"] = str(kubeconfig)
    if openai_base_url is not None:
        env["OPENAI_BASE_URL"] = openai_base_url
    if openai_model is not None:
        env["OPENAI_MODEL"] = openai_model
    return env


def _write_mock_overlay(
    overlay_path: Path,
    *,
    script_path: Path,
    host_port: int,
    canary: str,
) -> Path:
    content = (
        "services:\n"
        "  mock-upstream:\n"
        "    image: ${RCANNON_IMAGE:-rcannon:local}\n"
        "    pull_policy: never\n"
        '    user: "${RCANNON_UID:-10001}:${RCANNON_GID:-10001}"\n'
        "    command:\n"
        "      - python\n"
        "      - /etc/rcannon/mock_upstream.py\n"
        "      - --host\n"
        "      - 0.0.0.0\n"
        "      - --port\n"
        '      - "9000"\n'
        "      - --canary\n"
        f'      - "{canary}"\n'
        "    volumes:\n"
        "      - type: bind\n"
        f"        source: {script_path}\n"
        "        target: /etc/rcannon/mock_upstream.py\n"
        "        read_only: true\n"
        "    ports:\n"
        f'      - "127.0.0.1:{host_port}:9000"\n'
        "    read_only: true\n"
        "    tmpfs:\n"
        "      - /tmp\n"
        "    security_opt:\n"
        "      - no-new-privileges:true\n"
        "    cap_drop:\n"
        "      - ALL\n"
    )
    overlay_path.write_text(content, encoding="utf-8")
    return overlay_path


def _write_image_override_overlay(tmp_dir: Path) -> Path | None:
    """Write a temp Compose overlay for CI image/pull overrides."""
    image = os.environ.get("RCANNON_IMAGE", "").strip()
    pull_policy = os.environ.get("RCANNON_PULL_POLICY", "").strip()
    if not image and not pull_policy:
        return None
    lines = ["services:", "  rcannon:"]
    if image:
        lines.append(f"    image: {image}")
    if pull_policy:
        lines.append(f"    pull_policy: {pull_policy}")
    overlay = tmp_dir / "compose.image-override.yaml"
    overlay.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return overlay


def run_default_smoke(
    *,
    skip_ui: bool = False,
    ui_analyze_path: str | None = DEFAULT_UI_ANALYZE_PATH,
) -> None:
    """Smoke default Compose service (UI, REST, kubeconfig, MCP)."""
    with tempfile.TemporaryDirectory(prefix="rcannon-compose-def-") as tmp:
        compose_files = [
            REPO_ROOT / "compose.yaml",
        ]
        image_overlay = _write_image_override_overlay(Path(tmp))
        if image_overlay is not None:
            compose_files.append(image_overlay)
        env = _base_compose_env(kubeconfig=None)
        secrets = (DEFAULT_TOKEN, DEFAULT_OPENAI_KEY)
        try:
            _run_compose(compose_files, "up", "-d", "--no-build", env=env)
            _wait_for_http(
                f"{DEFAULT_BASE_URL}/api/health",
                headers={"Authorization": f"Bearer {DEFAULT_TOKEN}"},
            )
            check_rest_default(
                DEFAULT_BASE_URL,
                token=DEFAULT_TOKEN,
                namespace=DEFAULT_NAMESPACE,
                expect_missing_kubeconfig=True,
            )
            check_mcp_disabled(DEFAULT_BASE_URL)
            if not skip_ui:
                check_ui_get(DEFAULT_BASE_URL, forbidden_secrets=secrets)
                if ui_analyze_path:
                    check_ui_cross_origin_rejected(
                        DEFAULT_BASE_URL,
                        ui_analyze_path=ui_analyze_path,
                        namespace=DEFAULT_NAMESPACE,
                        forbidden_secrets=secrets,
                    )
                    check_ui_missing_kubeconfig(
                        DEFAULT_BASE_URL,
                        ui_analyze_path=ui_analyze_path,
                        namespace=DEFAULT_NAMESPACE,
                        forbidden_secrets=secrets,
                    )
            logs = _capture_service_logs(compose_files, "rcannon", env=env)
            check_container_logs(logs, forbidden_secrets=secrets)
        except Exception:
            _run_compose(compose_files, "logs", env=env, check=False)
            raise
        finally:
            _run_compose(
                compose_files, "down", "--remove-orphans", env=env, check=False
            )


def run_mock_all_modes_smoke(
    *,
    skip_ui: bool = False,
    ui_analyze_path: str | None = DEFAULT_UI_ANALYZE_PATH,
) -> None:
    """Verify base, optimal, and mas through Compose with mocks."""
    with tempfile.TemporaryDirectory(prefix="rcannon-compose-mock-") as tmp:
        tmp_dir = Path(tmp)
        script_copy = tmp_dir / "mock_upstream.py"
        shutil.copyfile(
            Path(__file__).with_name("mock_upstream.py"), script_copy
        )
        script_copy.chmod(0o644)

        mock_port = _free_loopback_port()
        kubeconfig = write_mock_kubeconfig(
            tmp_dir / "mock-kubeconfig.yaml",
            server_url=f"http://127.0.0.1:{mock_port}",
        )
        overlay = _write_mock_overlay(
            tmp_dir / "compose.mock-upstream.yaml",
            script_path=script_copy,
            host_port=mock_port,
            canary=DEFAULT_CANARY,
        )
        compose_files = [
            REPO_ROOT / "compose.yaml",
            overlay,
        ]
        image_overlay = _write_image_override_overlay(tmp_dir)
        if image_overlay is not None:
            compose_files.append(image_overlay)
        env = _base_compose_env(
            kubeconfig=kubeconfig,
            openai_base_url=f"http://127.0.0.1:{mock_port}/v1",
            openai_model="mock-model",
        )
        secrets = (DEFAULT_TOKEN, DEFAULT_OPENAI_KEY, DEFAULT_CANARY)
        ui_submit_ran = not skip_ui and bool(ui_analyze_path)
        min_mode_runs = 2 if ui_submit_ran else 1
        min_k8s_reads = 3 * min_mode_runs
        try:
            _run_compose(compose_files, "up", "-d", "--no-build", env=env)
            _wait_for_http(f"http://127.0.0.1:{mock_port}/healthz")
            _wait_for_http(
                f"{DEFAULT_BASE_URL}/api/health",
                headers={"Authorization": f"Bearer {DEFAULT_TOKEN}"},
            )
            check_mcp_disabled(DEFAULT_BASE_URL)
            if not skip_ui:
                check_ui_get(DEFAULT_BASE_URL, forbidden_secrets=secrets)
            check_rest_all_modes(
                DEFAULT_BASE_URL,
                token=DEFAULT_TOKEN,
                namespace=DEFAULT_NAMESPACE,
                forbidden_secrets=secrets,
            )
            if ui_submit_ran and ui_analyze_path:
                check_ui_cross_origin_rejected(
                    DEFAULT_BASE_URL,
                    ui_analyze_path=ui_analyze_path,
                    namespace=DEFAULT_NAMESPACE,
                    forbidden_secrets=secrets,
                )
                check_ui_all_modes(
                    DEFAULT_BASE_URL,
                    ui_analyze_path=ui_analyze_path,
                    namespace=DEFAULT_NAMESPACE,
                    forbidden_secrets=secrets,
                )

            with _http_client(timeout=5.0) as client:
                stats = client.get(
                    f"http://127.0.0.1:{mock_port}/stats"
                ).json()
            if stats["canary_leaked"]:
                raise AssertionError(
                    "Canary credential leaked to mock OpenAI provider."
                )
            for role in (
                "quick",
                "balanced",
                "mas_configuration",
                "mas_networking",
                "mas_events",
                "mas_telemetry",
                "mas_synthesizer",
            ):
                if stats["openai_roles"].get(role, 0) < min_mode_runs:
                    raise AssertionError(
                        f"Mock provider observed {role!r} fewer than "
                        f"{min_mode_runs} times: {stats!r}"
                    )
            expected_agents = [
                "configuration",
                "networking",
                "events",
                "telemetry",
            ]
            if stats["mas_synthesizer_agents"] != expected_agents:
                raise AssertionError(
                    "MAS synthesizer did not receive all 4 specialist "
                    f"reports: {stats['mas_synthesizer_agents']!r}"
                )
            for resource in (
                "pods",
                "configmaps",
                "services",
                "events",
                "logs",
                "metrics",
            ):
                if stats["k8s_reads"].get(resource, 0) < min_k8s_reads:
                    raise AssertionError(
                        f"Expected >= {min_k8s_reads} mock K8s reads for "
                        f"{resource!r}: {stats['k8s_reads']!r}"
                    )
        except Exception:
            _run_compose(compose_files, "logs", env=env, check=False)
            raise
        finally:
            _run_compose(
                compose_files, "down", "--remove-orphans", env=env, check=False
            )


def run_local_mcp_smoke(*, skip_ui: bool = False) -> None:
    """Smoke local-mcp overlay Compose service (REST, UI, MCP)."""
    with tempfile.TemporaryDirectory(prefix="rcannon-compose-mcp-") as tmp:
        kubeconfig = Path(tmp) / "dummy-kubeconfig.yaml"
        kubeconfig.write_text(
            "apiVersion: v1\nkind: Config\n"
            "clusters: []\ncontexts: []\nusers: []\n",
            encoding="utf-8",
        )
        kubeconfig.chmod(0o644)
        compose_files = [
            REPO_ROOT / "compose.yaml",
            REPO_ROOT / "examples/local-mcp/compose.yaml",
        ]
        image_overlay = _write_image_override_overlay(Path(tmp))
        if image_overlay is not None:
            compose_files.append(image_overlay)
        env = _base_compose_env(kubeconfig=kubeconfig)
        secrets = (DEFAULT_TOKEN, DEFAULT_OPENAI_KEY)
        try:
            _run_compose(compose_files, "up", "-d", "--no-build", env=env)
            _wait_for_http(
                f"{DEFAULT_BASE_URL}/api/health",
                headers={"Authorization": f"Bearer {DEFAULT_TOKEN}"},
            )
            if not skip_ui:
                check_ui_get(DEFAULT_BASE_URL, forbidden_secrets=secrets)
            check_local_mcp_enabled(DEFAULT_BASE_URL)
            logs = _capture_service_logs(compose_files, "rcannon", env=env)
            check_container_logs(logs, forbidden_secrets=secrets)
        except Exception:
            _run_compose(compose_files, "logs", env=env, check=False)
            raise
        finally:
            _run_compose(
                compose_files, "down", "--remove-orphans", env=env, check=False
            )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run offline Docker Compose smoke verification."
    )
    parser.add_argument(
        "command",
        choices=("default", "mock-all-modes", "local-mcp"),
    )
    parser.add_argument(
        "--skip-ui",
        action="store_true",
        help="Skip GET / and UI submit checks (diagnostic mode only).",
    )
    parser.add_argument(
        "--ui-analyze-path",
        default=(
            os.environ.get("RCANNON_SMOKE_UI_ANALYZE_PATH")
            or DEFAULT_UI_ANALYZE_PATH
        ),
        help=(
            "Same-origin UI JSON analyze endpoint path "
            f"(default: {DEFAULT_UI_ANALYZE_PATH}) to verify "
            "cross-origin rejection, missing kubeconfig, and all-mode "
            "submit."
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.command == "default":
        run_default_smoke(
            skip_ui=args.skip_ui,
            ui_analyze_path=args.ui_analyze_path,
        )
    elif args.command == "mock-all-modes":
        run_mock_all_modes_smoke(
            skip_ui=args.skip_ui,
            ui_analyze_path=args.ui_analyze_path,
        )
    else:
        run_local_mcp_smoke(skip_ui=args.skip_ui)
    return 0


if __name__ == "__main__":
    sys.exit(main())
