from importlib.resources import files
import json
from pathlib import Path

from jsonschema import validate
from pydantic import ValidationError
import pytest

from rcannon.contracts import EvidenceSnapshot, IncidentContext, RCAReport


def test_evidence_snapshot_accepts_collector_output() -> None:
    snapshot = EvidenceSnapshot.model_validate({
        "manifests": [{"kind": "Pod", "metadata": {"name": "worker"}}],
        "logs": [],
    })

    assert snapshot.model_dump(exclude_unset=True) == {
        "resources": [{"kind": "Pod", "metadata": {"name": "worker"}}],
        "logs": [],
    }


def test_evidence_snapshot_rejects_invalid_entries_and_extra_fields() -> None:
    with pytest.raises(ValidationError):
        EvidenceSnapshot.model_validate({"metrics": ["unstructured"]})
    with pytest.raises(ValidationError):
        EvidenceSnapshot.model_validate({"root-cause": {"cause": "hidden"}})


def test_incident_context_validates_and_serializes_utc_window() -> None:
    context = IncidentContext.model_validate({
        "incident": "The Pod never becomes Ready.",
        "time_window": {
            "start": "2026-01-15T11:00:00+01:00",
            "end": "2026-01-15T10:01:00Z",
        },
    })

    assert context.model_dump(mode="json")["time_window"] == {
        "start": "2026-01-15T10:00:00Z",
        "end": "2026-01-15T10:01:00Z",
    }


@pytest.mark.parametrize(
    "start", ["2026-01-15T10:00:00", "2026-01-15T11:00:00Z"]
)
def test_incident_context_rejects_invalid_windows(start: str) -> None:
    with pytest.raises(ValidationError):
        IncidentContext.model_validate({
            "incident": "The Pod never becomes Ready.",
            "time_window": {"start": start, "end": "2026-01-15T10:00:00Z"},
        })


@pytest.mark.parametrize(
    "change",
    [
        {"cause": "   "},
        {"causal_chain": 5},
        {"supporting_evidence": []},
        {"supporting_evidence": ["Valid evidence", "\t"]},
        {"confidence": "high"},
    ],
)
def test_rca_report_rejects_malformed_model_output(change: dict) -> None:
    report = {
        "cause": "Missing ConfigMap key",
        "causal_chain": "Mount setup fails and startup is blocked.",
        "supporting_evidence": ["The ConfigMap omits the requested key."],
        "remediation": "Add the missing key.",
        "recovery_check": "Confirm the worker starts.",
    }
    with pytest.raises(ValidationError):
        RCAReport.model_validate(report | change)


def test_existing_scenarios_match_shared_contracts() -> None:
    scenarios = Path(__file__).resolve().parents[3] / "examples/scenarios"
    paths = sorted(scenarios.glob("*/rca.json"))
    assert len(paths) == 16

    for path in paths:
        sample = json.loads(path.read_text(encoding="utf-8"))
        IncidentContext.model_validate(sample["context"])
        report = RCAReport.model_validate(sample["root-cause"])
        validate(report.model_dump(), RCAReport.model_json_schema())
        assert report.model_dump() == sample["root-cause"], path


def test_prompts_are_available_as_package_resources() -> None:
    prompts = files("rcannon").joinpath("prompts")
    for name in (
        "baseline.txt",
        "optimal.md",
        "mas/01-config.md",
        "mas/02-network.md",
        "mas/03-events.md",
        "mas/04-telemetry.md",
        "mas/report-synthesizer.md",
    ):
        assert prompts.joinpath(*name.split("/")).read_text(encoding="utf-8")


@pytest.mark.parametrize("start", [100, "100"])
def test_incident_context_rejects_numeric_epoch_values(start: object) -> None:
    with pytest.raises(ValidationError):
        IncidentContext.model_validate({
            "incident": "The Pod never becomes Ready.",
            "time_window": {
                "start": start,
                "end": "2026-01-15T10:00:00Z",
            },
        })


def test_snapshot_rejects_non_finite_evidence_numbers() -> None:
    with pytest.raises(ValidationError):
        EvidenceSnapshot.model_validate({"metrics": [{"cpu": float("nan")}]})


def test_snapshot_accepts_evidence_from_kubernetes_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from kubernetes import client

    from rcannon.evidence import collect_evidence

    with client.ApiClient() as api_client:
        core = client.CoreV1Api(api_client)
        pod = client.V1Pod(
            metadata=client.V1ObjectMeta(name="worker", namespace="demo"),
            status=client.V1PodStatus(phase="Pending", reason="Unschedulable"),
        )

        def list_pods(**kwargs: object) -> client.V1PodList:
            assert kwargs["namespace"] == "demo"
            return client.V1PodList(items=[pod])

        monkeypatch.setattr(core, "list_namespaced_pod", list_pods)
        snapshot = EvidenceSnapshot.model_validate(collect_evidence(
            namespace="demo",
            criteria=("checks",),
            core_api=core,
            custom_api=client.CustomObjectsApi(api_client),
        ))

    assert snapshot.checks[0]["target"] == "Pod/demo/worker"
    assert snapshot.checks[0]["result"]["reason"] == "Unschedulable"
