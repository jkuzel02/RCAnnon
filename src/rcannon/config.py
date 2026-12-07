"""Read RCAnnon settings from the process environment."""

from collections.abc import Mapping
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from rcannon.contracts import Workflow, is_kubernetes_namespace


DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
_BEARER_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*")


def _parse_bool_env(raw: str, env_name: str) -> bool:
    normalized = raw.lower()
    if normalized in ("", "false", "0", "no", "off"):
        return False
    if normalized in ("true", "1", "yes", "on"):
        return True
    raise ValueError(f"{env_name} must be a boolean.")


@dataclass(frozen=True)
class Settings:
    openai_api_key: str | None = field(default=None, repr=False)
    openai_base_url: str = DEFAULT_OPENAI_BASE_URL
    openai_model: str = DEFAULT_OPENAI_MODEL
    rcannon_kubeconfig_file: Path | None = None
    allowed_namespaces: tuple[str, ...] = ()
    restrict_namespaces: bool = False
    rcannon_api_token: str | None = field(default=None, repr=False)
    default_workflow: Workflow = Workflow.BALANCED
    enable_local_mcp: bool = False
    # Keep Web UI loopback-only unless an authenticating deployment
    # gateway sits in front of RCAnnon and authenticates remote users.
    allow_remote_ui: bool = False
    # Allow private/bridge peers for local Web UI only when the
    # container port is published exclusively on host loopback.
    ui_loopback_publish: bool = False

    def __post_init__(self) -> None:
        if (
            self.rcannon_api_token == "rcannon-local-test"
            and self.rcannon_kubeconfig_file is not None
        ):
            raise ValueError(
                "RCANNON_API_TOKEN must be replaced when "
                "RCANNON_KUBECONFIG_FILE is configured."
            )
        if (
            self.rcannon_api_token == "rcannon-local-test"
            and self.allow_remote_ui
        ):
            raise ValueError(
                "RCANNON_API_TOKEN must be replaced when "
                "RCANNON_ALLOW_REMOTE_UI is enabled."
            )

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        """Load validated settings even when credentials are absent."""
        env = os.environ if env is None else env

        def read(name: str) -> str:
            return env.get(name, "").strip()

        base_url = read("OPENAI_BASE_URL") or DEFAULT_OPENAI_BASE_URL
        try:
            url = urlsplit(base_url)
            valid_url = (
                url.scheme in ("http", "https")
                and url.hostname
                and url.port != 0
                and url.username is None
                and "?" not in base_url
                and "#" not in base_url
                and not any(char.isspace() for char in base_url)
            )
        except ValueError:
            valid_url = False
        if not valid_url:
            raise ValueError(
                "OPENAI_BASE_URL must be an HTTP(S) base URL without "
                "credentials, a query, or a fragment."
            )

        rcannon_kubeconfig_file = read("RCANNON_KUBECONFIG_FILE")
        rcannon_api_token = read("RCANNON_API_TOKEN")
        if (
            rcannon_api_token
            and not _BEARER_TOKEN.fullmatch(rcannon_api_token)
        ):
            raise ValueError("RCANNON_API_TOKEN must be a bearer token.")

        raw_namespaces = read("RCANNON_ALLOWED_NAMESPACES")
        namespaces = tuple(dict.fromkeys(
            name.strip() for name in raw_namespaces.split(",")
        )) if raw_namespaces else ()
        if not all(is_kubernetes_namespace(name) for name in namespaces):
            raise ValueError(
                "RCANNON_ALLOWED_NAMESPACES must contain a comma-separated "
                "list of Kubernetes namespace names."
            )

        workflow = read("RCANNON_DEFAULT_WORKFLOW") or Workflow.BALANCED
        try:
            default_workflow = Workflow(workflow)
        except ValueError:
            raise ValueError(
                "RCANNON_DEFAULT_WORKFLOW must be quick, balanced, or deep."
            ) from None

        restrict_namespaces = _parse_bool_env(
            read("RCANNON_RESTRICT_NAMESPACES"),
            "RCANNON_RESTRICT_NAMESPACES",
        )
        enable_local_mcp = _parse_bool_env(
            read("RCANNON_ENABLE_LOCAL_MCP"),
            "RCANNON_ENABLE_LOCAL_MCP",
        )
        allow_remote_ui = _parse_bool_env(
            read("RCANNON_ALLOW_REMOTE_UI"),
            "RCANNON_ALLOW_REMOTE_UI",
        )
        ui_loopback_publish = _parse_bool_env(
            read("RCANNON_UI_LOOPBACK_PUBLISH"),
            "RCANNON_UI_LOOPBACK_PUBLISH",
        )

        return cls(
            openai_api_key=read("OPENAI_API_KEY") or None,
            openai_base_url=base_url,
            openai_model=read("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL,
            rcannon_kubeconfig_file=(
                Path(rcannon_kubeconfig_file)
                if rcannon_kubeconfig_file
                else None
            ),
            allowed_namespaces=namespaces,
            restrict_namespaces=restrict_namespaces,
            rcannon_api_token=rcannon_api_token or None,
            default_workflow=default_workflow,
            enable_local_mcp=enable_local_mcp,
            allow_remote_ui=allow_remote_ui,
            ui_loopback_publish=ui_loopback_publish,
        )
