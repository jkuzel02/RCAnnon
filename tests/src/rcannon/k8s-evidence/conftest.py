from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def kubernetes_apis() -> tuple[Mock, Mock]:
    """Provide only the Kubernetes reads used by the evidence cases."""
    core_api = Mock(spec_set=[
        "list_namespaced_config_map",
        "list_namespaced_event",
        "list_namespaced_pod",
        "list_namespaced_service",
        "read_namespaced_pod_log",
    ])
    core_api.list_namespaced_config_map.return_value = SimpleNamespace(
        items=[]
    )
    core_api.list_namespaced_event.return_value = SimpleNamespace(items=[])
    core_api.list_namespaced_pod.return_value = SimpleNamespace(items=[])
    core_api.list_namespaced_service.return_value = SimpleNamespace(items=[])
    core_api.read_namespaced_pod_log.return_value = ""

    custom_api = Mock(spec_set=["list_namespaced_custom_object"])
    custom_api.list_namespaced_custom_object.return_value = {"items": []}
    return core_api, custom_api


@pytest.fixture
def incident_apis(kubernetes_apis: tuple[Mock, Mock]) -> tuple[Mock, Mock]:
    """Provide incident evidence with a distinct canary per source."""
    core_api, custom_api = kubernetes_apis
    metadata = {"name": "invoice-exporter", "namespace": "payments"}
    container = {"name": "exporter"}
    status = {
        "phase": "Pending",
        "reason": "Unschedulable",
        "message": "Scheduling failed. password=checks-canary",
    }
    pod = SimpleNamespace(
        metadata=SimpleNamespace(**metadata),
        spec=SimpleNamespace(containers=[SimpleNamespace(**container)]),
        status=SimpleNamespace(**status),
        to_dict=lambda: {
            "metadata": metadata,
            "spec": {"containers": [container]},
            "status": status,
        },
    )
    core_api.list_namespaced_pod.return_value = SimpleNamespace(items=[pod])

    config_map = {
        "metadata": {"name": "invoice-settings", "namespace": "payments"},
        "data": {"mode": "legacy", "password": "manifests-canary"},
    }
    core_api.list_namespaced_config_map.return_value = SimpleNamespace(
        items=[SimpleNamespace(**config_map, to_dict=lambda: config_map)]
    )

    event = {
        "metadata": metadata,
        "reason": "FailedScheduling",
        "message": "Scheduler reported password=events-canary",
    }
    core_api.list_namespaced_event.return_value = SimpleNamespace(
        items=[SimpleNamespace(**event, to_dict=lambda: event)]
    )
    core_api.read_namespaced_pod_log.return_value = (
        "exporter startup failed\nAuthorization: Bearer logs-canary\n"
    )
    custom_api.list_namespaced_custom_object.return_value = {
        "items": [{
            "apiVersion": "metrics.k8s.io/v1beta1",
            "kind": "PodMetrics",
            "metadata": {
                **metadata,
                "annotations": {"api-token": "metrics-canary"},
            },
            "timestamp": "2026-01-15T10:02:00Z",
            "window": "30s",
            "containers": [{
                "name": "exporter",
                "usage": {"cpu": "300m", "memory": "128Mi"},
            }],
        }],
    }
    return core_api, custom_api
