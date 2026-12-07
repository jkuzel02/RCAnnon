import json
import os
from pathlib import Path
import subprocess

import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]


def _fake_compose_env(
    *,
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
    env.pop("RCANNON_KUBECONFIG_FILE", None)
    env.pop("RCANNON_UID", None)
    env.pop("RCANNON_GID", None)
    if include_kubeconfig:
        env["RCANNON_KUBECONFIG_FILE"] = "/tmp/fake-kubeconfig"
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
    assert "RCANNON_UI_LOOPBACK_PUBLISH" not in dockerfile
    assert "RCANNON_KUBECONFIG_FILE=/etc/rcannon/kubeconfig" in dockerfile
    assert "UVICORN_LOG_CONFIG=/app/logging.json" in dockerfile
    assert "/app/src/rcannon/logging.json /app/logging.json" in dockerfile
    assert '"rcannon.server:create_app"' in dockerfile
    assert '"--factory"' in dockerfile
    assert '"--no-proxy-headers"' in dockerfile
    assert '"--log-config"' not in dockerfile
    assert '"/app/logging.json"' not in dockerfile


def test_compose_default_wiring() -> None:
    cfg = _run_compose_config("compose.yaml")
    svc = cfg["services"]["rcannon"]
    assert "build" not in svc
    assert svc["image"] == "ghcr.io/jkuzel02/rcannon:latest"
    assert svc["pull_policy"] == "always"
    assert svc["user"] == "1000:1000"

    env = svc["environment"]
    assert env["RCANNON_ENABLE_LOCAL_MCP"] == "false"
    assert "RCANNON_UI_LOOPBACK_PUBLISH" not in env
    assert "RCANNON_ALLOW_REMOTE_UI" not in env
    assert env["RCANNON_ALLOWED_NAMESPACES"] == "default"
    assert env["RCANNON_KUBECONFIG_FILE"] == "/etc/rcannon/kubeconfig"
    assert "RCA_KUBECONFIG_FILE" not in env
    assert "KUBECONFIG_FILE" not in env
    assert env["OPENAI_BASE_URL"] == "https://api.openai.com/v1"
    assert env["OPENAI_MODEL"] == "gpt-4o-mini"
    assert "UVICORN_LOG_CONFIG" not in env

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


def test_compose_uid_gid_overrides() -> None:
    cfg = _run_compose_config(
        "compose.yaml",
        env=_fake_compose_env(
            extra={
                "RCANNON_UID": "10001",
                "RCANNON_GID": "10001",
            },
        ),
    )
    svc = cfg["services"]["rcannon"]
    assert svc["image"] == "ghcr.io/jkuzel02/rcannon:latest"
    assert svc["user"] == "10001:10001"
    assert (
        svc["environment"]["RCANNON_KUBECONFIG_FILE"]
        == "/etc/rcannon/kubeconfig"
    )
    assert svc["volumes"][0]["source"] == "/tmp/fake-kubeconfig"


def test_compose_minimal_openai_key_only() -> None:
    env = os.environ.copy()
    for key in (
        "OPENAI_BASE_URL",
        "OPENAI_MODEL",
        "RCANNON_API_TOKEN",
        "RCANNON_ALLOWED_NAMESPACES",
        "RCANNON_KUBECONFIG_FILE",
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
    assert svc_env["RCANNON_KUBECONFIG_FILE"] == ""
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


def test_compose_passes_allowed_namespaces_with_default_api_token() -> None:
    env = _fake_compose_env(include_kubeconfig=False)
    env.pop("RCANNON_API_TOKEN", None)
    env["RCANNON_ALLOWED_NAMESPACES"] = "default"

    cfg = _run_compose_config("compose.yaml", env=env)
    svc_env = cfg["services"]["rcannon"]["environment"]
    assert svc_env["RCANNON_API_TOKEN"] == "rcannon-local-test"
    assert svc_env["RCANNON_ALLOWED_NAMESPACES"] == "default"


def test_compose_root_layout_and_image_override_wiring() -> None:
    assert (REPO_ROOT / "Dockerfile").is_file()
    assert (REPO_ROOT / "compose.yaml").is_file()
    assert not (REPO_ROOT / "compose.build.yaml").exists()
    assert not (REPO_ROOT / "compose.local-mcp.yaml").exists()
    assert (REPO_ROOT / "examples/local-mcp/compose.yaml").is_file()

    cfg = _run_compose_config(
        "compose.yaml",
        env=_fake_compose_env(
            extra={
                "RCANNON_IMAGE": "rcannon:local",
                "RCANNON_PULL_POLICY": "never",
            }
        ),
    )
    svc = cfg["services"]["rcannon"]
    assert svc["image"] == "rcannon:local"
    assert svc["pull_policy"] == "never"


def test_compose_local_mcp_overlay_wiring() -> None:
    cfg = _run_compose_config(
        "compose.yaml", "examples/local-mcp/compose.yaml"
    )
    svc = cfg["services"]["rcannon"]
    assert svc["environment"]["RCANNON_ENABLE_LOCAL_MCP"] == "true"
    assert "RCANNON_UI_LOOPBACK_PUBLISH" not in svc["environment"]
    assert "UVICORN_LOG_CONFIG" not in svc["environment"]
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


def test_dockerignore_and_packaging_include_src_assets() -> None:
    dockerignore = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8")
    lines = [
        line.strip()
        for line in dockerignore.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert "*" in lines
    assert "!src/" in lines
    assert "!src/**" in lines
    assert "!.env" not in lines
    assert "!tests/" not in lines

    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY src ./src" in dockerfile
    assert "uv sync --locked --no-dev --no-editable" in dockerfile

    cfg = _run_compose_config("compose.yaml")
    assert list(cfg["services"].keys()) == ["rcannon"]
    ports = cfg["services"]["rcannon"]["ports"]
    assert len(ports) == 1
    assert ports[0]["host_ip"] == "127.0.0.1"
    assert str(ports[0]["published"]) == "8000"
    assert ports[0]["target"] == 8000


def test_ci_compose_smoke_job_structure() -> None:
    import yaml

    workflow = yaml.safe_load(
        (REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    )
    job = workflow["jobs"]["compose-smoke"]
    steps = job["steps"]
    step_names = [step.get("name", "") for step in steps]
    run_blocks = [step.get("run", "") for step in steps if "run" in step]
    combined_runs = "\n".join(run_blocks)

    build_steps = [
        step for step in steps
        if "docker build -t rcannon:ci ." in step.get("run", "")
    ]
    assert len(build_steps) == 1
    assert job["env"]["RCANNON_IMAGE"] == "rcannon:ci"
    assert job["env"]["RCANNON_PULL_POLICY"] == "never"
    assert "--no-build" in combined_runs or "tests.compose_smoke.runner" in (
        combined_runs
    )

    assert any(
        "UI" in name and "REST" in name and "MCP" in name
        for name in step_names
    ), f"Expected named UI/REST/MCP default smoke step in {step_names}"
    assert any(
        "mock" in name.lower() and "mode" in name.lower()
        for name in step_names
    ), f"Expected named mock-provider all-mode step in {step_names}"
    assert any(
        "local overlay" in name.lower() and "mcp" in name.lower()
        for name in step_names
    ), f"Expected named local MCP overlay step in {step_names}"

    assert job["env"]["RCANNON_SMOKE_UI_ANALYZE_PATH"] == "/ui/analyze"
    assert "--skip-ui" not in combined_runs

    for block in run_blocks:
        if "python" in block:
            assert "uv run --locked" in block


def test_getting_started_mentions_web_ui_and_kubeconfig() -> None:
    doc = (REPO_ROOT / "docs/getting-started.md").read_text(encoding="utf-8")
    assert "http://127.0.0.1:8000" in doc
    assert "OPENAI_API_KEY" in doc
    assert "namespace" in doc.lower()
    assert "workflow" in doc.lower()
    assert "kubeconfig" in doc.lower()
    assert "incident" in doc.lower()
    assert "(container-image.md)" in doc
    assert "(user-guide.md)" in doc


def test_testing_doc_paths_and_pyproject_dx_settings() -> None:
    import re

    testing_doc = (REPO_ROOT / "docs/testing.md").read_text(encoding="utf-8")
    referenced = set(re.findall(r"tests/[A-Za-z0-9_./-]+", testing_doc))
    assert referenced
    for rel_path in sorted(referenced):
        cleaned = rel_path.rstrip(".,)")
        assert (REPO_ROOT / cleaned).exists(), f"Missing path: {cleaned}"

    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "uv_build>=0.11.7,<0.12" not in pyproject
    assert "uv_build>=0.11.7,<1.0" in pyproject
    assert "filterwarnings" in pyproject
    assert "langsmith" in pyproject

    getting_started = (REPO_ROOT / "docs/getting-started.md").read_text(
        encoding="utf-8"
    )
    assert "Docker Desktop" in getting_started


def test_docs_cover_standalone_compose_and_kubernetes_deployments() -> None:
    getting_started = (REPO_ROOT / "docs/getting-started.md").read_text(
        encoding="utf-8"
    )
    assert "uvicorn rcannon.server:create_app --factory" in getting_started
    assert "uv run --locked" in getting_started
    assert "docker compose up -d" in getting_started
    assert "Kubernetes" in getting_started
    assert "RCANNON_ENABLE_LOCAL_MCP=false" in getting_started
    assert (
        getting_started.index("## 1. Deploy the testing cluster")
        < getting_started.index("## 2. Deploy test Kubernetes manifests")
        < getting_started.index("## 3. Deploy RCAnnon")
        < getting_started.index("### Option 1: Docker Compose")
        < getting_started.index("### Option 2: Kubernetes")
        < getting_started.index("### Option 3: Standalone Python (`uv`)")
        < getting_started.index("## 4. Clean up")
    )
    import yaml

    for manifest in (
        "examples/k8s/incidents/crashloop.yaml",
        "examples/k8s/incidents/missing-configmap-key.yaml",
        "examples/k8s/incidents/service-selector-mismatch.yaml",
    ):
        assert manifest in getting_started
        manifest_path = REPO_ROOT / manifest
        assert manifest_path.is_file()
        docs = [
            doc
            for doc in yaml.safe_load_all(
                manifest_path.read_text(encoding="utf-8")
            )
            if doc
        ]
        assert docs

    architecture = (REPO_ROOT / "docs/architecture.md").read_text(
        encoding="utf-8"
    )
    assert "standalone" in architecture.lower()
    assert "kubernetes" in architecture.lower()
    assert "diagrams/architecture.svg" in architecture
    assert (REPO_ROOT / "docs/diagrams/architecture.svg").is_file()
    assert (REPO_ROOT / "docs/diagrams/architecture.drawio").is_file()
    arch_svg = (REPO_ROOT / "docs/diagrams/architecture.svg").read_text(
        encoding="utf-8"
    )
    assert "Web UI" in arch_svg
    assert "Quick · Balanced · Deep" in arch_svg
    assert "OpenTelemetry" not in arch_svg

    user_guide = (REPO_ROOT / "docs/user-guide.md").read_text(encoding="utf-8")
    assert "uvicorn rcannon.server:create_app --factory" in user_guide
