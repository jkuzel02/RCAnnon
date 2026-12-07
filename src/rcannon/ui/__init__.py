"""Package-native HTML, CSS, and JS assets for the Web UI."""

from collections.abc import Sequence
from functools import lru_cache
import html
from importlib.resources import files
import re

from rcannon.contracts import Workflow

K8S_KIND_ICON_MAP: dict[str, str] = {
    "Pod": "pod",
    "Deployment": "deploy",
    "ReplicaSet": "rs",
    "Service": "svc",
    "Ingress": "ing",
    "NetworkPolicy": "netpol",
    "ConfigMap": "cm",
    "Secret": "secret",
    "PersistentVolumeClaim": "pvc",
    "ServiceAccount": "sa",
    "Role": "role",
    "RoleBinding": "rb",
    "ClusterRole": "role",
    "ClusterRoleBinding": "rb",
    "Node": "node",
    "Namespace": "ns",
}

_ICON_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_FONT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


_WORKFLOW_LABELS = {
    Workflow.QUICK.value: "Quick (Plain text)",
    Workflow.BALANCED.value: "Balanced (Structured RCA)",
    Workflow.DEEP.value: "Deep (Multi-Agent RCA)",
}


@lru_cache(maxsize=8)
def load_ui_asset(filename: str) -> str:
    """Read a UTF-8 static asset from the rcannon.ui package."""
    return files("rcannon.ui").joinpath(filename).read_text(encoding="utf-8")


@lru_cache(maxsize=2)
def load_ui_logo() -> bytes:
    """Read the bundled transparent RCAnnon PNG logo."""
    return files("rcannon.ui").joinpath("logo.png").read_bytes()


@lru_cache(maxsize=32)
def _read_ui_icon(stem: str) -> bytes | None:
    """Read a validated SVG icon from rcannon.ui.icons."""
    icon_file = files("rcannon.ui").joinpath("icons", f"{stem}.svg")
    if not icon_file.is_file():
        return None
    return icon_file.read_bytes()


def load_ui_icon(name: str) -> bytes | None:
    """Load a bundled SVG icon by stem or filename safely."""
    if not isinstance(name, str) or not name:
        return None
    stem = name[:-4] if name.endswith(".svg") else name
    if not _ICON_NAME_RE.fullmatch(stem):
        return None
    return _read_ui_icon(stem)


@lru_cache(maxsize=8)
def _read_ui_font(stem: str) -> bytes | None:
    """Read a validated WOFF2 font from rcannon.ui.fonts."""
    font_file = files("rcannon.ui").joinpath("fonts", f"{stem}.woff2")
    if not font_file.is_file():
        return None
    return font_file.read_bytes()


def load_ui_font(name: str) -> bytes | None:
    """Load a bundled WOFF2 font by stem or filename safely."""
    if not isinstance(name, str) or not name:
        return None
    stem = name[:-6] if name.endswith(".woff2") else name
    if not _FONT_NAME_RE.fullmatch(stem):
        return None
    return _read_ui_font(stem)


def render_ui_page(
    *,
    allowed_namespaces: Sequence[str],
    workflows: Sequence[str],
    default_workflow: Workflow,
    kubeconfig_configured: bool,
    api_token_configured: bool,
    restrict_namespaces: bool = False,
) -> str:
    """Render the stateless UI document with escaped server state."""
    if allowed_namespaces:
        namespace_options = "\n".join(
            (
                f'<option value="{html.escape(ns, quote=True)}">'
                f"{html.escape(ns)}</option>"
            )
            for ns in allowed_namespaces
        )
        namespace_disabled = ""
    else:
        placeholder = (
            "No allowlisted namespaces configured"
            if restrict_namespaces
            else "No namespaces available"
        )
        namespace_options = (
            f'<option value="" disabled selected>{placeholder}</option>'
        )
        namespace_disabled = " disabled"

    workflow_lines: list[str] = []
    for name in workflows:
        escaped_val = html.escape(name, quote=True)
        label = html.escape(_WORKFLOW_LABELS.get(name, name))
        selected_attr = " selected" if name == default_workflow.value else ""
        workflow_lines.append(
            f'<option value="{escaped_val}"{selected_attr}>{label}</option>'
        )
    workflow_options = "\n".join(workflow_lines)

    notices: list[str] = []
    if not kubeconfig_configured:
        notices.append(
            "RCANNON_KUBECONFIG_FILE is not configured. Configure a dedicated "
            "read-only kubeconfig before running cluster analysis."
        )
    if not allowed_namespaces:
        if restrict_namespaces:
            notices.append(
                "RCANNON_RESTRICT_NAMESPACES is enabled but "
                "RCANNON_ALLOWED_NAMESPACES is empty. Add at least one "
                "Kubernetes namespace to the allowlist before running "
                "analysis."
            )
        elif kubeconfig_configured:
            notices.append(
                "No Kubernetes namespaces could be discovered. Grant "
                "read-only 'list namespaces' RBAC or set "
                "RCANNON_RESTRICT_NAMESPACES=true with "
                "RCANNON_ALLOWED_NAMESPACES."
            )
    if not api_token_configured:
        notices.append(
            "RCANNON_API_TOKEN is not configured on the server. Set a bearer "
            "token before running analysis."
        )

    if notices:
        items = "\n".join(
            f"<li>{html.escape(message)}</li>" for message in notices
        )
        notices_html = (
            '<section id="config-notices" class="panel panel-warning" '
            'role="status" aria-live="polite">'
            "<h2>Configuration Required</h2>"
            f'<ul class="notice-list">{items}</ul>'
            "</section>"
        )
    else:
        notices_html = ""

    template = load_ui_asset("index.html")
    rendered = template.replace("<!--RCANNON_NOTICES-->", notices_html)
    rendered = rendered.replace(
        "<!--RCANNON_NAMESPACE_OPTIONS-->", namespace_options
    )
    rendered = rendered.replace(
        "<!--RCANNON_NAMESPACE_DISABLED-->", namespace_disabled
    )
    rendered = rendered.replace(
        "<!--RCANNON_WORKFLOW_OPTIONS-->", workflow_options
    )
    return rendered
