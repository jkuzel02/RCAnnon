import json
import os
from pathlib import Path
import subprocess

import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]


def _fake_compose_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "OPENAI_API_KEY": "sk-test-fake",
            "RCANNON_API_TOKEN": "tok-test-fake",
            "RCANNON_ALLOWED_NAMESPACES": "default",
            "KUBECONFIG_FILE": "/tmp/fake-kubeconfig",
        }
    )
    env.pop("OPENAI_BASE_URL", None)
    env.pop("OPENAI_MODEL", None)
    return env


def _run_compose_config(*compose_files: str) -> dict:
    cmd = ["docker", "compose", "--env-file", "/dev/null"]
    for f in compose_files:
        cmd.extend(["-f", str(REPO_ROOT / f)])
    cmd.extend(["config", "--format", "json"])
    result = subprocess.run(
        cmd,
        cwd=REPO_ROOT,
        env=_fake_compose_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        pytest.fail(
            f"docker compose config failed ({result.returncode}): "
            f"{result.stderr}"
        )
    return json.loads(result.stdout)


def test_dockerfile_wiring() -> None:
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "UV_PYTHON_DOWNLOADS=never" in dockerfile
    assert "RCANNON_ENABLE_LOCAL_MCP=false" in dockerfile
    assert "KUBECONFIG_FILE=/etc/rcannon/kubeconfig" in dockerfile
    assert '"rcannon.server:create_app"' in dockerfile
    assert '"--factory"' in dockerfile
    assert '"--no-proxy-headers"' in dockerfile


def test_compose_default_wiring() -> None:
    cfg = _run_compose_config("compose.yaml")
    svc = cfg["services"]["rcannon"]
    assert "build" not in svc
    assert svc["image"].startswith("ghcr.io/jkuzel02/rcannon:")

    env = svc["environment"]
    assert env["RCANNON_ENABLE_LOCAL_MCP"] == "false"
    assert env["KUBECONFIG_FILE"] == "/etc/rcannon/kubeconfig"
    assert env["OPENAI_BASE_URL"] == ""
    assert env["OPENAI_MODEL"] == ""

    volumes = svc["volumes"]
    assert len(volumes) == 1
    vol = volumes[0]
    assert vol["target"] == "/etc/rcannon/kubeconfig"
    assert vol["read_only"] is True


def test_compose_build_overlay_wiring() -> None:
    cfg = _run_compose_config("compose.yaml", "compose.build.yaml")
    svc = cfg["services"]["rcannon"]
    assert svc["image"] == "rcannon:local"
    args = svc["build"]["args"]
    assert "RCANNON_UID" in args
    assert "RCANNON_GID" in args


def test_compose_local_mcp_overlay_wiring() -> None:
    cfg = _run_compose_config("compose.yaml", "compose.local-mcp.yaml")
    svc = cfg["services"]["rcannon"]
    assert svc["environment"]["RCANNON_ENABLE_LOCAL_MCP"] == "true"
    assert svc["network_mode"] == "host"
    assert not svc.get("ports")
    assert svc["command"] == [
        "uvicorn",
        "rcannon.server:create_app",
        "--factory",
        "--host",
        "127.0.0.1",
        "--port",
        "8000",
        "--no-proxy-headers",
    ]
