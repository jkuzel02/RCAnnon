from pathlib import Path

import pytest

from rcannon.config import Settings
from rcannon.contracts import Workflow


def test_settings_defaults_leave_credentials_and_kubeconfig_unset() -> None:
    settings = Settings.from_env({})

    assert settings.openai_base_url == "https://api.openai.com/v1"
    assert settings.openai_model == "gpt-4o-mini"
    assert settings.openai_api_key is None
    assert settings.rcannon_api_token is None
    assert settings.rca_kubeconfig_file is None
    assert settings.allowed_namespaces == ()
    assert settings.default_workflow is Workflow.BALANCED
    assert settings.enable_local_mcp is False
    assert settings.allow_remote_ui is False
    assert settings.ui_loopback_publish is False


def test_settings_load_overrides_and_hide_credentials_in_repr() -> None:
    settings = Settings.from_env({
        "OPENAI_BASE_URL": " https://llm.example.org/v1 ",
        "OPENAI_MODEL": " operator-model ",
        "OPENAI_API_KEY": "provider-secret",
        "RCANNON_API_TOKEN": "api-secret",
        "RCA_KUBECONFIG_FILE": " /etc/rcannon/kubeconfig ",
        "RCANNON_ALLOWED_NAMESPACES": " demo,rca-01, demo ",
        "RCANNON_DEFAULT_WORKFLOW": "deep",
    })

    assert settings.openai_base_url == "https://llm.example.org/v1"
    assert settings.openai_model == "operator-model"
    assert settings.openai_api_key == "provider-secret"
    assert settings.rcannon_api_token == "api-secret"
    assert settings.rca_kubeconfig_file == Path("/etc/rcannon/kubeconfig")
    assert settings.allowed_namespaces == ("demo", "rca-01")
    assert settings.default_workflow is Workflow.DEEP
    assert "secret" not in repr(settings)


def test_settings_reads_real_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_BASE_URL", " ")
    monkeypatch.setenv("OPENAI_MODEL", " ")
    monkeypatch.setenv("OPENAI_API_KEY", " ")
    monkeypatch.setenv("RCANNON_API_TOKEN", " ")
    monkeypatch.setenv("RCA_KUBECONFIG_FILE", " ")
    monkeypatch.setenv("KUBECONFIG_FILE", " ")
    monkeypatch.setenv("RCANNON_ALLOWED_NAMESPACES", " demo ")
    monkeypatch.setenv("RCANNON_DEFAULT_WORKFLOW", "quick")

    settings = Settings.from_env()

    assert settings.openai_api_key is None
    assert settings.rcannon_api_token is None
    assert settings.rca_kubeconfig_file is None
    assert settings.openai_base_url == "https://api.openai.com/v1"
    assert settings.openai_model == "gpt-4o-mini"
    assert settings.allowed_namespaces == ("demo",)
    assert settings.default_workflow is Workflow.QUICK


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("OPENAI_BASE_URL", "file:///tmp/provider"),
        ("OPENAI_BASE_URL", "https://user:canary-key@example.org/v1"),
        ("OPENAI_BASE_URL", "https://example.org:invalid/v1"),
        ("OPENAI_BASE_URL", "https://example.org/v1?token=canary-key"),
        ("RCANNON_API_TOKEN", "invalid bearer canary-key"),
        ("RCANNON_ALLOWED_NAMESPACES", "demo,*"),
        ("RCANNON_ALLOWED_NAMESPACES", "demo,,qa"),
        ("RCANNON_ALLOWED_NAMESPACES", "../demo"),
        ("RCANNON_DEFAULT_WORKFLOW", "legacy"),
        ("RCANNON_ENABLE_LOCAL_MCP", "canary-key"),
        ("RCANNON_ALLOW_REMOTE_UI", "canary-key"),
        ("RCANNON_UI_LOOPBACK_PUBLISH", "canary-key"),
    ],
)
def test_settings_reject_invalid_configuration_without_echoing_values(
    name: str, value: str
) -> None:
    with pytest.raises(ValueError, match=name) as error:
        Settings.from_env({name: value})

    assert "canary-key" not in str(error.value)


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        (
            {"RCA_KUBECONFIG_FILE": "/etc/rcannon/primary-kubeconfig"},
            Path("/etc/rcannon/primary-kubeconfig"),
        ),
        (
            {"KUBECONFIG_FILE": "/etc/rcannon/legacy-kubeconfig"},
            Path("/etc/rcannon/legacy-kubeconfig"),
        ),
        (
            {
                "RCA_KUBECONFIG_FILE": "/etc/rcannon/primary-kubeconfig",
                "KUBECONFIG_FILE": "/etc/rcannon/legacy-kubeconfig",
            },
            Path("/etc/rcannon/primary-kubeconfig"),
        ),
        (
            {
                "RCA_KUBECONFIG_FILE": " ",
                "KUBECONFIG_FILE": "/etc/rcannon/legacy-kubeconfig",
            },
            Path("/etc/rcannon/legacy-kubeconfig"),
        ),
    ],
)
def test_settings_kubeconfig_env_precedence(
    env: dict[str, str], expected: Path
) -> None:
    settings = Settings.from_env(env)
    assert settings.rca_kubeconfig_file == expected


def test_settings_allow_local_test_token_without_kubeconfig() -> None:
    settings = Settings.from_env({"RCANNON_API_TOKEN": "rcannon-local-test"})
    assert settings.rcannon_api_token == "rcannon-local-test"
    assert settings.rca_kubeconfig_file is None


@pytest.mark.parametrize(
    "kubeconfig_env",
    [
        {"RCA_KUBECONFIG_FILE": "/etc/rcannon/kubeconfig"},
        {"KUBECONFIG_FILE": "/etc/rcannon/kubeconfig"},
    ],
)
def test_settings_reject_local_test_token_with_kubeconfig(
    kubeconfig_env: dict[str, str],
) -> None:
    env = {"RCANNON_API_TOKEN": "rcannon-local-test", **kubeconfig_env}
    with pytest.raises(ValueError, match="RCANNON_API_TOKEN"):
        Settings.from_env(env)


def test_settings_allow_remote_ui_parsing_and_local_token_guard() -> None:
    assert Settings.from_env({}).allow_remote_ui is False
    assert (
        Settings.from_env({"RCANNON_ALLOW_REMOTE_UI": "false"}).allow_remote_ui
        is False
    )
    assert (
        Settings.from_env({"RCANNON_ALLOW_REMOTE_UI": "true"}).allow_remote_ui
        is True
    )
    with pytest.raises(ValueError, match="RCANNON_API_TOKEN"):
        Settings.from_env({
            "RCANNON_API_TOKEN": "rcannon-local-test",
            "RCANNON_ALLOW_REMOTE_UI": "true",
        })


def test_settings_ui_loopback_publish_parsing_and_local_token() -> None:
    assert Settings.from_env({}).ui_loopback_publish is False
    assert (
        Settings.from_env(
            {"RCANNON_UI_LOOPBACK_PUBLISH": "false"}
        ).ui_loopback_publish
        is False
    )
    assert (
        Settings.from_env(
            {"RCANNON_UI_LOOPBACK_PUBLISH": "true"}
        ).ui_loopback_publish
        is True
    )
    # Allowed with Compose's default local test token when no
    # kubeconfig or remote UI mode is enabled.
    quick_start = Settings.from_env({
        "RCANNON_API_TOKEN": "rcannon-local-test",
        "RCANNON_UI_LOOPBACK_PUBLISH": "true",
    })
    assert quick_start.ui_loopback_publish is True
    assert quick_start.allow_remote_ui is False

    # Still rejects local test token once kubeconfig is configured.
    with pytest.raises(ValueError, match="RCANNON_API_TOKEN"):
        Settings.from_env({
            "RCANNON_API_TOKEN": "rcannon-local-test",
            "RCANNON_UI_LOOPBACK_PUBLISH": "true",
            "RCA_KUBECONFIG_FILE": "/etc/rcannon/kubeconfig",
        })
