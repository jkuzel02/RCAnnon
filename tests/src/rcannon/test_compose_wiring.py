import json
import os
from pathlib import Path
import subprocess

import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]


def _fake_compose_env(
    *,
    use_legacy_kubeconfig: bool = False,
    include_kubeconfig: bool = True,
    extra: dict[str, str] | None = None,
) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "OPENAI_API_KEY": "sk-test-fake",
            "RCANNON_API_TOKEN": "tok-test-fake",
            "RCANNON_ALLOWED_NAMESPACES": "default",
        }
    )
    env.pop("OPENAI_BASE_URL", None)
    env.pop("OPENAI_MODEL", None)
    env.pop("RCA_KUBECONFIG_FILE", None)
    env.pop("KUBECONFIG_FILE", None)
    env.pop("RCANNON_UID", None)
    env.pop("RCANNON_GID", None)
    if include_kubeconfig:
        key = (
            "KUBECONFIG_FILE"
            if use_legacy_kubeconfig
            else "RCA_KUBECONFIG_FILE"
        )
        env[key] = "/tmp/fake-kubeconfig"
    if extra:
        env.update(extra)
    return env


def _run_compose_config(
    *compose_files: str,
    env: dict[str, str] | None = None,
) -> dict:
    cmd = ["docker", "compose", "--env-file", "/dev/null"]
    for f in compose_files:
        cmd.extend(["-f", str(REPO_ROOT / f)])
    cmd.extend(["config", "--format", "json"])
    result = subprocess.run(
        cmd,
        cwd=REPO_ROOT,
        env=env if env is not None else _fake_compose_env(),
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
    assert "RCANNON_UI_LOOPBACK_PUBLISH=true" not in dockerfile
    assert "RCA_KUBECONFIG_FILE=/etc/rcannon/kubeconfig" in dockerfile
    assert '"rcannon.server:create_app"' in dockerfile
    assert '"--factory"' in dockerfile
    assert '"--no-proxy-headers"' in dockerfile


def test_compose_default_wiring() -> None:
    cfg = _run_compose_config("compose.yaml")
    svc = cfg["services"]["rcannon"]
    assert "build" not in svc
    assert svc["image"] == "ghcr.io/jkuzel02/rcannon:latest"
    assert svc["pull_policy"] == "always"
    assert svc["user"] == "10001:10001"

    env = svc["environment"]
    assert env["RCANNON_ENABLE_LOCAL_MCP"] == "false"
    assert env["RCANNON_UI_LOOPBACK_PUBLISH"] == "true"
    assert env["RCANNON_ALLOWED_NAMESPACES"] == "default"
    assert env["RCA_KUBECONFIG_FILE"] == "/etc/rcannon/kubeconfig"
    assert env["KUBECONFIG_FILE"] == ""
    assert env["OPENAI_BASE_URL"] == "https://api.openai.com/v1"
    assert env["OPENAI_MODEL"] == "gpt-4o-mini"

    ports = svc["ports"]
    assert len(ports) == 1
    assert ports[0]["host_ip"] == "127.0.0.1"
    assert str(ports[0]["published"]) == "8000"
    assert ports[0]["target"] == 8000

    compose_header = (REPO_ROOT / "compose.yaml").read_text(
        encoding="utf-8"
    ).splitlines()[0]
    assert "UI" in compose_header

    volumes = svc["volumes"]
    assert len(volumes) == 1
    vol = volumes[0]
    assert vol["source"] == "/tmp/fake-kubeconfig"
    assert vol["target"] == "/etc/rcannon/kubeconfig"
    assert vol["read_only"] is True


def test_compose_custom_provider_overrides() -> None:
    cfg = _run_compose_config(
        "compose.yaml",
        env=_fake_compose_env(
            extra={
                "OPENAI_BASE_URL": "https://example.invalid/v1",
                "OPENAI_MODEL": "custom-model",
            },
        ),
    )
    env = cfg["services"]["rcannon"]["environment"]
    assert env["OPENAI_BASE_URL"] == "https://example.invalid/v1"
    assert env["OPENAI_MODEL"] == "custom-model"


def test_compose_legacy_kubeconfig_fallback_and_overrides() -> None:
    cfg = _run_compose_config(
        "compose.yaml",
        env=_fake_compose_env(
            use_legacy_kubeconfig=True,
            extra={
                "RCANNON_UID": "1000",
                "RCANNON_GID": "1000",
            },
        ),
    )
    svc = cfg["services"]["rcannon"]
    assert svc["image"] == "ghcr.io/jkuzel02/rcannon:latest"
    assert svc["user"] == "1000:1000"
    assert svc["environment"]["KUBECONFIG_FILE"] == "/etc/rcannon/kubeconfig"
    assert svc["volumes"][0]["source"] == "/tmp/fake-kubeconfig"


def test_compose_minimal_openai_key_only() -> None:
    env = os.environ.copy()
    for key in (
        "OPENAI_BASE_URL",
        "OPENAI_MODEL",
        "RCANNON_API_TOKEN",
        "RCANNON_ALLOWED_NAMESPACES",
        "RCA_KUBECONFIG_FILE",
        "KUBECONFIG_FILE",
        "RCANNON_UID",
        "RCANNON_GID",
    ):
        env.pop(key, None)
    env["OPENAI_API_KEY"] = "sk-test-fake"

    cfg = _run_compose_config("compose.yaml", env=env)
    svc = cfg["services"]["rcannon"]
    svc_env = svc["environment"]
    assert svc_env["OPENAI_API_KEY"] == "sk-test-fake"
    assert svc_env["RCANNON_API_TOKEN"] == "rcannon-local-test"
    assert svc_env["RCA_KUBECONFIG_FILE"] == ""
    assert svc_env["KUBECONFIG_FILE"] == ""
    assert svc_env["RCANNON_ALLOWED_NAMESPACES"] == ""
    assert svc_env["OPENAI_BASE_URL"] == "https://api.openai.com/v1"
    assert svc_env["OPENAI_MODEL"] == "gpt-4o-mini"

    volumes = svc["volumes"]
    assert len(volumes) == 1
    vol = volumes[0]
    assert vol["source"] == str(
        REPO_ROOT / "examples/k8s/unconfigured-kubeconfig.yaml"
    )
    assert vol["target"] == "/etc/rcannon/kubeconfig"
    assert vol["read_only"] is True


def test_compose_gates_allowed_namespaces_without_api_token() -> None:
    env = _fake_compose_env(include_kubeconfig=False)
    env.pop("RCANNON_API_TOKEN", None)
    env["RCANNON_ALLOWED_NAMESPACES"] = "default"

    cfg = _run_compose_config("compose.yaml", env=env)
    svc_env = cfg["services"]["rcannon"]["environment"]
    assert svc_env["RCANNON_API_TOKEN"] == "rcannon-local-test"
    assert svc_env["RCANNON_ALLOWED_NAMESPACES"] == ""


def test_compose_build_overlay_wiring() -> None:
    cfg = _run_compose_config("compose.yaml", "compose.build.yaml")
    svc = cfg["services"]["rcannon"]
    assert svc["image"] == "rcannon:local"
    assert svc["pull_policy"] == "never"
    args = svc["build"]["args"]
    assert "RCANNON_UID" in args
    assert "RCANNON_GID" in args


def test_compose_local_mcp_overlay_wiring() -> None:
    cfg = _run_compose_config("compose.yaml", "compose.local-mcp.yaml")
    svc = cfg["services"]["rcannon"]
    assert svc["environment"]["RCANNON_ENABLE_LOCAL_MCP"] == "true"
    assert svc["environment"]["RCANNON_UI_LOOPBACK_PUBLISH"] == "false"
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
