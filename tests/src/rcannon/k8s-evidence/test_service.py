from importlib import import_module
import json
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest


EVIDENCE_CRITERIA = ("manifests", "events", "logs", "metrics", "checks")


@pytest.mark.parametrize("criterion", EVIDENCE_CRITERIA)
def test_collect_evidence_returns_empty_requested_source(
    kubernetes_apis: tuple[Mock, Mock],
    criterion: str,
) -> None:
    """Check that an empty source still appears in the snapshot."""
    service = import_module("rcannon.k8s-evidence")
    core_api, custom_api = kubernetes_apis

    evidence = service.collect_evidence(
        namespace="payments",
        criteria=(criterion,),
        core_api=core_api,
        custom_api=custom_api,
    )

    print("\n===== Empty Kubernetes Evidence Test Results =====\n")

    assert evidence == {criterion: []}, evidence
    core_api.read_namespaced_pod_log.assert_not_called()
    print(f"✅ The empty snapshot contains only the requested {criterion}.")


@pytest.mark.parametrize(
    ("criterion", "expected_text", "canary"),
    [
        ("manifests", "invoice-settings", "manifests-canary"),
        ("events", "FailedScheduling", "events-canary"),
        ("logs", "exporter startup failed", "logs-canary"),
        ("metrics", "300m", "metrics-canary"),
        ("checks", "invoice-exporter", "checks-canary"),
    ],
)
def test_collect_evidence_keeps_requested_diagnostics_and_redacts_secrets(
    incident_apis: tuple[Mock, Mock],
    criterion: str,
    expected_text: str,
    canary: str,
) -> None:
    """Check filtering, read scope, and credential redaction."""
    service = import_module("rcannon.k8s-evidence")
    core_api, custom_api = incident_apis

    evidence = service.collect_evidence(
        namespace="payments",
        criteria=(criterion,),
        core_api=core_api,
        custom_api=custom_api,
    )

    print("\n===== Kubernetes Evidence Redaction Test Results =====\n")

    assert set(evidence) == {criterion}, set(evidence)
    source_text = json.dumps(evidence[criterion])
    assert expected_text in source_text, f"Missing diagnostic from {criterion}"
    assert canary not in source_text, f"Credential leaked in {criterion}"

    # The mock specs only expose reads. Check each read's namespace.
    api_calls = core_api.mock_calls + custom_api.mock_calls
    assert api_calls, f"No Kubernetes read was made for {criterion}"
    for api_call in api_calls:
        assert api_call.kwargs.get("namespace") == "payments", api_call

    if criterion == "events":
        assert core_api.mock_calls == [
            call.list_namespaced_event(namespace="payments")
        ]
    if criterion == "metrics":
        custom_api.list_namespaced_custom_object.assert_called_once_with(
            group="metrics.k8s.io",
            version="v1beta1",
            namespace="payments",
            plural="pods",
        )
    else:
        custom_api.list_namespaced_custom_object.assert_not_called()

    if criterion != "logs":
        core_api.read_namespaced_pod_log.assert_not_called()
    print(f"✅ The {criterion} snapshot kept diagnostics and scoped its reads.")


def test_collect_evidence_keeps_requests_independent(
    incident_apis: tuple[Mock, Mock],
) -> None:
    """Check that requests for different namespaces stay independent."""
    service = import_module("rcannon.k8s-evidence")
    core_api, custom_api = incident_apis
    first_evidence = service.collect_evidence(
        namespace="payments",
        criteria=EVIDENCE_CRITERIA,
        core_api=core_api,
        custom_api=custom_api,
    )

    core_api.list_namespaced_event.return_value = SimpleNamespace(items=[])
    second_evidence = service.collect_evidence(
        namespace="shipping",
        criteria=("events",),
        core_api=core_api,
        custom_api=custom_api,
    )

    print("\n===== Kubernetes Evidence Request Isolation Results =====\n")

    assert set(first_evidence) == set(EVIDENCE_CRITERIA), set(first_evidence)
    assert "FailedScheduling" in json.dumps(first_evidence["events"])
    assert "-canary" not in json.dumps(first_evidence)
    assert second_evidence == {"events": []}, second_evidence
    assert core_api.list_namespaced_event.call_args_list == [
        call(namespace="payments"),
        call(namespace="shipping"),
    ]
    print("✅ The second namespace received its own empty events snapshot.")
