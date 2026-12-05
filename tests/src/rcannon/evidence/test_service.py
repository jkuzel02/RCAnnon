from importlib import import_module
import json
import logging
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
    service = import_module("rcannon.evidence")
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
    service = import_module("rcannon.evidence")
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
            call.list_namespaced_event(
                namespace="payments", _request_timeout=(3, 10)
            )
        ]
    if criterion == "metrics":
        custom_api.list_namespaced_custom_object.assert_called_once_with(
            group="metrics.k8s.io",
            version="v1beta1",
            namespace="payments",
            plural="pods",
            _request_timeout=(3, 10),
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
    service = import_module("rcannon.evidence")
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
        call(namespace="payments", _request_timeout=(3, 10)),
        call(namespace="shipping", _request_timeout=(3, 10)),
    ]
    print("✅ The second namespace received its own empty events snapshot.")


@pytest.mark.parametrize(
    ("namespace", "criteria"),
    [(None, ("events",)), ("", ("logs",)),
     ("payments/../system", ("events",)),
     ("payments", ("logs", "secrets"))],
)
def test_collect_evidence_rejects_invalid_requests_before_reading(
    kubernetes_apis: tuple[Mock, Mock],
    namespace: str | None,
    criteria: tuple[str, ...],
) -> None:
    service = import_module("rcannon.evidence")
    core_api, custom_api = kubernetes_apis

    with pytest.raises(ValueError):
        service.collect_evidence(
            namespace=namespace,
            criteria=criteria,
            core_api=core_api,
            custom_api=custom_api,
        )

    assert not core_api.mock_calls
    assert not custom_api.mock_calls


def test_collect_evidence_uses_only_pods_from_requested_namespace(
    kubernetes_apis: tuple[Mock, Mock],
) -> None:
    service = import_module("rcannon.evidence")
    core_api, custom_api = kubernetes_apis
    pods = [
        {
            "metadata": {"name": "worker", "namespace": "payments"},
            "spec": {"containers": [{"name": "app"}]},
            "status": {
                "phase": "Running",
                "containerStatuses": [{"name": "app", "restartCount": 1}],
            },
        },
        {
            "metadata": {"name": "other", "namespace": "shipping"},
            "spec": {"containers": [{"name": "app"}]},
        },
    ]
    core_api.list_namespaced_pod.return_value.items = pods
    core_api.read_namespaced_pod_log.side_effect = [
        "current health check",
        "previous startup failed",
    ]

    evidence = service.collect_evidence(
        namespace="payments",
        criteria=("manifests", "logs", "checks", "logs"),
        core_api=core_api,
        custom_api=custom_api,
    )

    core_api.list_namespaced_pod.assert_called_once_with(
        namespace="payments", _request_timeout=(3, 10)
    )
    assert [item["metadata"]["name"] for item in evidence["manifests"]] == [
        "worker",
    ]
    assert [item["previous"] for item in evidence["logs"]] == [False, True]
    assert [item["message"] for item in evidence["logs"]] == [
        "current health check",
        "previous startup failed",
    ]
    for log_call in core_api.read_namespaced_pod_log.call_args_list:
        assert log_call.kwargs["namespace"] == "payments"
        assert log_call.kwargs["name"] == "worker"
        assert log_call.kwargs["limit_bytes"] > 0
        assert log_call.kwargs["tail_lines"] > 0
    assert "shipping" not in json.dumps(evidence)


def test_collect_evidence_redacts_opaque_data_without_mutating_sources(
    kubernetes_apis: tuple[Mock, Mock],
) -> None:
    service = import_module("rcannon.evidence")
    core_api, custom_api = kubernetes_apis
    config_map = {
        "metadata": {"name": "settings", "namespace": "payments"},
        "data": {"settings.yaml": "opaque-cfg-canary"},
        "binaryData": {"archive": "opaque-binary-canary"},
    }
    pod = {
        "metadata": {
            "name": "worker",
            "namespace": "payments",
            "annotations": {
                "kubectl.kubernetes.io/last-applied-configuration":
                    "opaque-annotation-canary",
            },
        },
        "spec": {
            "containers": [{
                "name": "app",
                "env": [
                    {"name": "CUSTOM_SETTING", "value": "opaque-env-canary"},
                    {
                        "name": "FROM_SECRET",
                        "valueFrom": {
                            "secretKeyRef": {
                                "name": "credentials", "key": "id",
                            }
                        },
                    },
                ],
            }],
        },
    }
    core_api.list_namespaced_config_map.return_value.items = [config_map]
    core_api.list_namespaced_pod.return_value.items = [pod]

    evidence = service.collect_evidence(
        namespace="payments",
        criteria=("manifests",),
        core_api=core_api,
        custom_api=custom_api,
    )

    report = json.dumps(evidence)
    assert "canary" not in report
    assert "settings.yaml" in report
    assert "credentials" in report
    assert config_map["data"]["settings.yaml"] == "opaque-cfg-canary"
    env = pod["spec"]["containers"][0]["env"]
    assert env[0]["value"] == "opaque-env-canary"


def test_collect_evidence_uses_empty_metrics_when_api_is_unavailable(
    kubernetes_apis: tuple[Mock, Mock],
) -> None:
    service = import_module("rcannon.evidence")
    core_api, custom_api = kubernetes_apis
    error = RuntimeError("metrics API unavailable")
    error.status = 404
    custom_api.list_namespaced_custom_object.side_effect = error

    assert service.collect_evidence(
        namespace="payments",
        criteria=("metrics",),
        core_api=core_api,
        custom_api=custom_api,
    ) == {"metrics": []}


def test_collect_evidence_hides_api_error_body(
    kubernetes_apis: tuple[Mock, Mock],
) -> None:
    service = import_module("rcannon.evidence")
    core_api, custom_api = kubernetes_apis
    error = RuntimeError("Bearer denied-canary")
    error.status = 403
    core_api.list_namespaced_event.side_effect = error

    with pytest.raises(service.EvidenceReadError, match="events.*403") as exc:
        service.collect_evidence(
            namespace="payments",
            criteria=("events",),
            core_api=core_api,
            custom_api=custom_api,
        )
    assert "denied-canary" not in str(exc.value)
    assert exc.value.__suppress_context__


def test_collect_evidence_scrubs_structured_log_credentials(
    incident_apis: tuple[Mock, Mock],
) -> None:
    service = import_module("rcannon.evidence")
    core_api, custom_api = incident_apis
    core_api.read_namespaced_pod_log.return_value = (
        '{"message":"database startup failed",'
        '"authorization":"Basic encoded-canary",'
        '"secret":"standalone-canary",'
        '"url":"https://user:url-canary@db.example.org/health"}'
    )

    evidence = service.collect_evidence(
        namespace="payments",
        criteria=("logs",),
        core_api=core_api,
        custom_api=custom_api,
    )

    report = json.dumps(evidence)
    assert "canary" not in report
    assert "database startup failed" in report
    assert "db.example.org/health" in report


def test_collect_evidence_preserves_serialized_api_objects(
    incident_apis: tuple[Mock, Mock],
) -> None:
    service = import_module("rcannon.evidence")
    core_api, custom_api = incident_apis
    source = core_api.list_namespaced_config_map.return_value.items[0]

    evidence = service.collect_evidence(
        namespace="payments",
        criteria=("manifests",),
        core_api=core_api,
        custom_api=custom_api,
    )

    assert evidence["manifests"]
    assert source.to_dict()["data"] == {
        "mode": "legacy", "password": "manifests-canary",
    }


def test_collect_evidence_accepts_null_metric_items(
    kubernetes_apis: tuple[Mock, Mock],
) -> None:
    service = import_module("rcannon.evidence")
    core_api, custom_api = kubernetes_apis
    custom_api.list_namespaced_custom_object.return_value = {"items": None}

    assert service.collect_evidence(
        namespace="payments",
        criteria=("metrics",),
        core_api=core_api,
        custom_api=custom_api,
    ) == {"metrics": []}


def test_collect_evidence_handles_snake_case_pod_log_metadata(
    kubernetes_apis: tuple[Mock, Mock],
) -> None:
    service = import_module("rcannon.evidence")
    core_api, custom_api = kubernetes_apis
    core_api.list_namespaced_pod.return_value.items = [{
        "metadata": {"name": "worker", "namespace": "payments"},
        "spec": {"init_containers": [{"name": "init"}]},
        "status": {
            "init_container_statuses": [{"name": "init", "restart_count": 1}],
        },
    }]
    core_api.read_namespaced_pod_log.side_effect = ["running", "failed"]

    result = service.collect_evidence(
        namespace="payments",
        criteria=("logs",),
        core_api=core_api,
        custom_api=custom_api,
    )

    assert [item["previous"] for item in result["logs"]] == [False, True]


def test_collect_evidence_redacts_a_flag_value_without_hiding_next_arg(
    kubernetes_apis: tuple[Mock, Mock],
) -> None:
    service = import_module("rcannon.evidence")
    core_api, custom_api = kubernetes_apis
    core_api.list_namespaced_pod.return_value.items = [{
        "metadata": {"name": "worker", "namespace": "payments"},
        "spec": {"containers": [{
            "name": "app",
            "args": ["--token", "-canary-token", "--legacy-export"],
        }]},
    }]

    result = service.collect_evidence(
        namespace="payments",
        criteria=("manifests",),
        core_api=core_api,
        custom_api=custom_api,
    )

    report = json.dumps(result)
    assert "canary" not in report
    assert "--legacy-export" in report


def test_collect_evidence_logs_sanitized_read_error(
    kubernetes_apis: tuple[Mock, Mock],
    caplog: pytest.LogCaptureFixture,
) -> None:
    service = import_module("rcannon.evidence")
    core_api, custom_api = kubernetes_apis
    error = RuntimeError("Bearer denied-log-canary")
    error.status = 403
    core_api.list_namespaced_event.side_effect = error

    with caplog.at_level(logging.INFO, logger="rcannon"):
        with pytest.raises(service.EvidenceReadError):
            service.collect_evidence(
                namespace="payments",
                criteria=("events",),
                core_api=core_api,
                custom_api=custom_api,
            )

    records = [r for r in caplog.records if r.name == "rcannon.evidence"]
    assert records
    for record in records:
        assert record.exc_info is None
        assert record.exc_text is None
    joined = "\n".join(r.getMessage() for r in records)
    assert "category=events" in joined
    assert "HTTP 403" in joined
    assert "denied-log-canary" not in joined
    assert "Bearer" not in joined


def test_collect_evidence_logs_partial_outcomes_and_non_http_errors(
    kubernetes_apis: tuple[Mock, Mock],
    caplog: pytest.LogCaptureFixture,
) -> None:
    service = import_module("rcannon.evidence")
    core_api, custom_api = kubernetes_apis

    # 404 metrics API unavailable -> partial outcome warning.
    metrics_err = RuntimeError("metrics-secret-canary")
    metrics_err.status = 404
    custom_api.list_namespaced_custom_object.side_effect = metrics_err

    # Two containers missing logs (400/404) + one foreign pod.
    core_api.list_namespaced_pod.return_value.items = [
        {
            "metadata": {"name": "worker-1", "namespace": "payments"},
            "spec": {"containers": [{"name": "app"}, {"name": "sidecar"}]},
        },
        {
            "metadata": {"name": "foreign-pod", "namespace": "secret-ns"},
            "spec": {"containers": [{"name": "app"}]},
        },
    ]
    log_err_400 = RuntimeError("log-400-canary")
    log_err_400.status = 400
    log_err_404 = RuntimeError("log-404-canary")
    log_err_404.status = 404
    core_api.read_namespaced_pod_log.side_effect = [log_err_400, log_err_404]

    with caplog.at_level(logging.INFO, logger="rcannon"):
        snapshot = service.collect_evidence(
            namespace="payments",
            criteria=("logs", "metrics"),
            core_api=core_api,
            custom_api=custom_api,
        )
        assert snapshot == {"logs": [], "metrics": []}

        # Non-HTTP read failure logs sanitized error_type.
        core_api.list_namespaced_event.side_effect = TimeoutError(
            "timeout-host-canary"
        )
        with pytest.raises(service.EvidenceReadError):
            service.collect_evidence(
                namespace="payments",
                criteria=("events",),
                core_api=core_api,
                custom_api=custom_api,
            )

    records = [r for r in caplog.records if r.name == "rcannon.evidence"]
    for record in records:
        assert record.exc_info is None
        assert record.exc_text is None
    joined = "\n".join(r.getMessage() for r in records)

    assert (
        "Kubernetes evidence partial category=metrics namespace=payments"
    ) in joined
    # Aggregated single warning for both unavailable container logs.
    log_partials = [
        r for r in records
        if "Kubernetes evidence partial category=logs" in r.getMessage()
    ]
    assert len(log_partials) == 1
    assert "unavailable=2" in log_partials[0].getMessage()
    assert "Kubernetes evidence filtered category=pods namespace=payments" in (
        joined
    )
    assert "skipped=1" in joined
    assert "error_type=TimeoutError" in joined

    for forbidden in (
        "metrics-secret-canary",
        "log-400-canary",
        "log-404-canary",
        "timeout-host-canary",
        "worker-1",
        "sidecar",
        "foreign-pod",
        "secret-ns",
    ):
        assert forbidden not in joined
