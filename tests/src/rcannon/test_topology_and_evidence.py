"""Offline tests for zero-token topology and supporting evidence."""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from rcannon.config import Settings
from rcannon.contracts import (
    EvidenceSnapshot,
    IncidentContext,
    RCAReport,
    Workflow,
)
from rcannon.evidence_table import build_evidence_rows
from rcannon.server import create_app
from rcannon.service import RCAnnonService
from rcannon.topology import build_topology
import rcannon.ui as rcannon_ui


LOCAL_CLIENT = ("127.0.0.1", 50000)
REMOTE_CLIENT = ("198.51.100.10", 50000)


def _settings(
    *,
    token: str = "test-secret-token",
    namespaces: tuple[str, ...] = ("demo",),
) -> Settings:
    return Settings(
        openai_api_key="test-openai-key",
        rcannon_kubeconfig_file=Path("/tmp/fake-kubeconfig"),
        allowed_namespaces=namespaces,
        rcannon_api_token=token,
        enable_local_mcp=False,
    )


def _rich_snapshot_dict() -> dict[str, list[dict[str, Any]]]:
    return {
        "manifests": [
            {
                "kind": "Service",
                "metadata": {"name": "web-svc", "namespace": "demo"},
                "spec": {
                    "selector": {"app": "web"},
                    "ports": [{"port": 80, "targetPort": 8080}],
                },
            },
            {
                "kind": "Pod",
                "metadata": {
                    "name": "web-0",
                    "namespace": "demo",
                    "labels": {"app": "web"},
                    "ownerReferences": [
                        {"kind": "ReplicaSet", "name": "web-rs"}
                    ],
                },
                "spec": {
                    "nodeName": "kind-worker",
                    "containers": [
                        {
                            "name": "web",
                            "image": "nginx:1.25",
                            "env": [
                                {
                                    "name": "APP_MODE",
                                    "valueFrom": {
                                        "configMapKeyRef": {
                                            "name": "web-cfg",
                                            "key": "mode",
                                        }
                                    },
                                }
                            ],
                        }
                    ],
                },
                "status": {
                    "phase": "Pending",
                    "containerStatuses": [
                        {
                            "name": "web",
                            "ready": False,
                            "restartCount": 3,
                            "state": {
                                "waiting": {
                                    "reason": "CreateContainerConfigError",
                                    "message": (
                                        'couldn\'t find key "mode" '
                                        'in ConfigMap demo/web-cfg'
                                    ),
                                }
                            },
                        }
                    ],
                },
            },
            {
                "kind": "ConfigMap",
                "metadata": {"name": "web-cfg", "namespace": "demo"},
                "data": {"other_key": "[REDACTED]"},
            },
            {
                "kind": "Pod",
                "metadata": {
                    "name": "healthy-0",
                    "namespace": "demo",
                    "labels": {"app": "helper"},
                },
                "spec": {"containers": [{"name": "helper"}]},
                "status": {
                    "phase": "Running",
                    "containerStatuses": [
                        {"name": "helper", "ready": True, "restartCount": 0}
                    ],
                },
            },
        ],
        "events": [
            {
                "type": "Warning",
                "reason": "Failed",
                "involvedObject": {"kind": "Pod", "name": "web-0"},
                "message": (
                    'Error: couldn\'t find key "mode" in ConfigMap '
                    "demo/web-cfg"
                ),
            }
        ],
        "logs": [
            {
                "source": "Pod/demo/web-0",
                "container": "web",
                "previous": False,
                "message": "FATAL: missing APP_MODE env var",
            }
        ],
        "metrics": [
            {
                "metadata": {"name": "web-0", "namespace": "demo"},
                "containers": [
                    {
                        "name": "web",
                        "usage": {"cpu": "12m", "memory": "32Mi"},
                    }
                ],
            }
        ],
        "checks": [
            {
                "target": "Pod/demo/web-0",
                "type": "pod_status",
                "result": {"phase": "Pending"},
            }
        ],
    }


def _sample_report() -> RCAReport:
    return RCAReport(
        cause="ConfigMap/web-cfg is missing required key 'mode'.",
        causal_chain=(
            "Service/web-svc routes to Pod/web-0, which fails with "
            "CreateContainerConfigError due to missing key in "
            "ConfigMap/web-cfg."
        ),
        supporting_evidence=[
            "Pod/web-0 event reports missing key 'mode' in ConfigMap/web-cfg."
        ],
        remediation="Add key 'mode' to ConfigMap/web-cfg.",
        recovery_check="Pod/web-0 becomes Running and Ready.",
    )


class _StubAnalysisService:
    async def analyze(
        self,
        context: IncidentContext,
        workflow: Workflow | str | None = None,
    ) -> str | RCAReport:
        if workflow == Workflow.QUICK:
            return "Baseline free-text RCA."
        return _sample_report()

    async def close(self) -> None:
        return None


def _fake_k8s_factory():
    class _DummyClient:
        def close(self) -> None:
            return None

    def _factory(_path: Path | None) -> tuple[Any, Any, Any]:
        return object(), object(), _DummyClient()

    return _factory


def test_build_topology_extracts_nodes_edges_and_statuses() -> None:
    snapshot = EvidenceSnapshot.model_validate(_rich_snapshot_dict())
    report = _sample_report()

    diagram = build_topology(snapshot, report)
    assert diagram is not None

    nodes_by_id = {node.id: node for node in diagram.nodes}
    assert "ConfigMap/web-cfg" in nodes_by_id
    assert "Pod/web-0" in nodes_by_id
    assert "Service/web-svc" in nodes_by_id
    assert "ReplicaSet/web-rs" in nodes_by_id
    assert "Pod/healthy-0" in nodes_by_id

    assert nodes_by_id["ConfigMap/web-cfg"].status == "fault"
    assert nodes_by_id["Pod/web-0"].status == "fault"
    assert nodes_by_id["Service/web-svc"].status == "warning"
    assert nodes_by_id["Pod/healthy-0"].status == "healthy"

    edge_map = {
        (edge.source, edge.target): edge.status for edge in diagram.edges
    }
    assert edge_map[("Service/web-svc", "Pod/web-0")] == "fault"
    assert edge_map[("ReplicaSet/web-rs", "Pod/web-0")] == "fault"
    assert edge_map[("Pod/web-0", "ConfigMap/web-cfg")] == "fault"


def test_build_topology_returns_none_when_no_k8s_objects_exist() -> None:
    snapshot = EvidenceSnapshot()
    report = RCAReport(
        cause="Insufficient evidence to identify any cluster object.",
        causal_chain="No resources were collected.",
        supporting_evidence=["Snapshot is empty."],
        remediation="Check cluster access.",
        recovery_check="Resources are visible.",
    )
    assert build_topology(snapshot, report) is None


def test_analyze_api_includes_topology_only_for_structured_workflows() -> None:
    snapshot = _rich_snapshot_dict()

    def _collector(**_kwargs: Any) -> dict[str, list[dict[str, Any]]]:
        return snapshot

    service = RCAnnonService(
        _settings(),
        analysis_service=_StubAnalysisService(),
        collector=_collector,
        k8s_client_factory=_fake_k8s_factory(),
    )
    app = create_app(_settings(), service=service)
    headers = {"Authorization": "Bearer test-secret-token"}

    with TestClient(app) as client:
        base_resp = client.post(
            "/api/analyze",
            headers=headers,
            json={
                "namespace": "demo",
                "incident": "Pod failing",
                "workflow": "quick",
            },
        )
        assert base_resp.status_code == 200
        assert base_resp.json()["topology"] is None

        opt_resp = client.post(
            "/api/analyze",
            headers=headers,
            json={
                "namespace": "demo",
                "incident": "Pod failing",
                "workflow": "balanced",
            },
        )
        assert opt_resp.status_code == 200
        opt_body = opt_resp.json()
        assert opt_body["topology"] is not None
        assert len(opt_body["topology"]["nodes"]) >= 3
        assert len(opt_body["topology"]["edges"]) >= 2

        mas_resp = client.post(
            "/api/analyze",
            headers=headers,
            json={
                "namespace": "demo",
                "incident": "Pod failing",
                "workflow": "deep",
            },
        )
        assert mas_resp.status_code == 200
        assert mas_resp.json()["topology"] is not None

        probe_resp = client.post(
            "/api/analyze",
            headers=headers,
            json={
                "namespace": "demo",
                "incident": "test",
                "workflow": "balanced",
            },
        )
        assert probe_resp.status_code == 200
        assert probe_resp.json()["topology"] is None


def test_ui_icons_route_serves_svg_and_rejects_cross_origin(
    monkeypatch,
) -> None:
    fake_svg = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'

    def _fake_load_ui_icon(name: str) -> bytes | None:
        if name in ("pod", "pod.svg"):
            return fake_svg
        return None

    monkeypatch.setattr(
        rcannon_ui, "load_ui_icon", _fake_load_ui_icon, raising=False
    )

    service = RCAnnonService(
        _settings(),
        analysis_service=_StubAnalysisService(),
        k8s_client_factory=_fake_k8s_factory(),
    )
    app = create_app(_settings(), service=service)

    with TestClient(app, client=LOCAL_CLIENT) as client:
        ok = client.get(
            "/ui/icons/pod.svg",
            headers={"Host": "127.0.0.1:8000"},
        )
        assert ok.status_code == 200
        assert ok.headers["content-type"].startswith("image/svg+xml")
        assert ok.headers["cache-control"] == "no-store"
        assert ok.headers["x-content-type-options"] == "nosniff"
        assert ok.content == fake_svg

        missing = client.get(
            "/ui/icons/nonexistent.svg",
            headers={"Host": "127.0.0.1:8000"},
        )
        assert missing.status_code == 404

    with TestClient(app, client=REMOTE_CLIENT) as remote_client:
        allowed = remote_client.get(
            "/ui/icons/pod.svg",
            headers={"Host": "rcannon.example.com"},
        )
        assert allowed.status_code == 200
        denied = remote_client.get(
            "/ui/icons/pod.svg",
            headers={
                "Host": "rcannon.example.com",
                "Origin": "https://evil.example.com",
            },
        )
        assert denied.status_code == 403


def test_build_evidence_rows_extracts_all_types_for_implicated_resources(
) -> None:
    snapshot = EvidenceSnapshot.model_validate(_rich_snapshot_dict())
    report = _sample_report()

    rows = build_evidence_rows(snapshot, report)
    assert rows is not None
    types_present = {row.type for row in rows}
    assert {
        "Pod Status",
        "Event",
        "Log",
        "Manifest",
        "Metric",
        "Check",
    }.issubset(types_present)
    # Unrelated healthy pod should not crowd out implicated evidence.
    assert all("healthy-0" not in row.resource for row in rows)
    assert any(
        row.type == "Event" and "web-0" in row.resource
        and "couldn't find key" in row.excerpt
        for row in rows
    )
    assert any(
        row.type == "Log" and "web-0" in row.resource
        and "FATAL: missing APP_MODE" in row.excerpt
        for row in rows
    )


def test_build_evidence_rows_preserves_credential_redaction() -> None:
    raw_snapshot = _rich_snapshot_dict()
    raw_snapshot["logs"] = [
        {
            "source": "Pod/demo/web-0",
            "container": "web",
            "previous": False,
            "message": (
                "Authorization: Bearer top-secret-token-123 "
                "password=my-db-pass"
            ),
        }
    ]
    snapshot = EvidenceSnapshot.model_validate(raw_snapshot)
    rows = build_evidence_rows(snapshot, _sample_report())
    assert rows is not None
    joined = "\n".join(row.excerpt for row in rows)
    assert "top-secret-token-123" not in joined
    assert "my-db-pass" not in joined
    assert "[REDACTED]" in joined


def test_build_evidence_rows_returns_none_for_empty_snapshot() -> None:
    assert build_evidence_rows(EvidenceSnapshot(), _sample_report()) is None


def test_analyze_api_includes_evidence_rows_only_for_structured_modes(
) -> None:
    snapshot = _rich_snapshot_dict()

    def _collector(**_kwargs: Any) -> dict[str, list[dict[str, Any]]]:
        return snapshot

    service = RCAnnonService(
        _settings(),
        analysis_service=_StubAnalysisService(),
        collector=_collector,
        k8s_client_factory=_fake_k8s_factory(),
    )
    app = create_app(_settings(), service=service)
    headers = {"Authorization": "Bearer test-secret-token"}

    with TestClient(app) as client:
        base_resp = client.post(
            "/api/analyze",
            headers=headers,
            json={
                "namespace": "demo",
                "incident": "Pod failing",
                "workflow": "quick",
            },
        )
        assert base_resp.status_code == 200
        assert base_resp.json()["evidence_rows"] is None

        opt_resp = client.post(
            "/api/analyze",
            headers=headers,
            json={
                "namespace": "demo",
                "incident": "Pod failing",
                "workflow": "balanced",
            },
        )
        assert opt_resp.status_code == 200
        rows = opt_resp.json()["evidence_rows"]
        assert isinstance(rows, list) and len(rows) >= 3
        assert set(rows[0].keys()) == {"type", "resource", "excerpt"}

        mas_resp = client.post(
            "/api/analyze",
            headers=headers,
            json={
                "namespace": "demo",
                "incident": "Pod failing",
                "workflow": "deep",
            },
        )
        assert mas_resp.status_code == 200
        assert isinstance(mas_resp.json()["evidence_rows"], list)

        off_topic = client.post(
            "/api/analyze",
            headers=headers,
            json={
                "namespace": "demo",
                "incident": "What is the current weather in Brno?",
                "workflow": "balanced",
            },
        )
        assert off_topic.status_code == 200
        assert off_topic.json()["evidence_rows"] is None
