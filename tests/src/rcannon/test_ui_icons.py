"""Tests for bundled Kubernetes SVG icons and icon loader helper."""

import xml.etree.ElementTree as ET

import pytest

from rcannon.ui import K8S_KIND_ICON_MAP, load_ui_icon


EXPECTED_KIND_MAP = {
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

EXPECTED_ICONS = (
    "pod",
    "deploy",
    "rs",
    "svc",
    "ing",
    "netpol",
    "cm",
    "secret",
    "pvc",
    "sa",
    "role",
    "rb",
    "node",
    "ns",
    "k8s",
)


def test_k8s_kind_icon_map_covers_expected_kinds() -> None:
    """K8S_KIND_ICON_MAP maps all core Kubernetes kinds to stems."""
    for kind, stem in EXPECTED_KIND_MAP.items():
        assert K8S_KIND_ICON_MAP.get(kind) == stem


def test_every_mapped_kind_has_a_loadable_icon() -> None:
    """Every target icon in K8S_KIND_ICON_MAP is bundled and valid."""
    for kind, stem in K8S_KIND_ICON_MAP.items():
        data = load_ui_icon(stem)
        assert isinstance(data, bytes), f"Missing icon for {kind}: {stem}"
        assert len(data) > 0


@pytest.mark.parametrize("icon_name", EXPECTED_ICONS)
def test_load_ui_icon_returns_valid_safe_svg(icon_name: str) -> None:
    """Bundled SVG icons parse cleanly as static Kubernetes SVGs."""
    raw = load_ui_icon(icon_name)
    assert isinstance(raw, bytes)
    assert load_ui_icon(f"{icon_name}.svg") == raw

    text = raw.decode("utf-8")
    root = ET.fromstring(text)
    assert root.tag == "{http://www.w3.org/2000/svg}svg"
    assert root.attrib.get("viewBox")

    lowered = text.lower()
    assert "#326ce5" in lowered
    assert "<script" not in lowered
    assert "javascript:" not in lowered
    assert "onload=" not in lowered
    assert "onerror=" not in lowered


@pytest.mark.parametrize(
    "bad_name",
    [
        "",
        ".svg",
        "nonexistent",
        "nonexistent.svg",
        "..",
        "../index.html",
        "../__init__.py",
        "../../pyproject.toml",
        "../icons/pod.svg",
        "/etc/passwd",
        "subdir/pod",
        "pod/../../etc/passwd",
        "..\\index.html",
        "pod.svg.svg",
        "pod\x00",
        "POD",
    ],
)
def test_load_ui_icon_rejects_unknown_and_traversal_names(
    bad_name: str,
) -> None:
    """Unknown names and path traversal attempts return None."""
    assert load_ui_icon(bad_name) is None
