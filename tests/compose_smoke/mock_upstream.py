"""Stdlib-only mock Kubernetes and OpenAI upstream for smoke tests."""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import signal
import threading
from typing import Any
from urllib.parse import urlsplit


DEFAULT_CANARY = "rcannon-smoke-canary-secret-9481"

_CONFIG_REPORT: dict[str, Any] = {
    "agent": "configuration",
    "anomalies": [
        {
            "resource": "Pod/demo/invoice-worker",
            "field": "spec.volumes[0].configMap.items[0].key",
            "issue": (
                "Pod volume requires key invoice-layout, which is missing "
                "from ConfigMap/demo/invoice-settings."
            ),
            "severity": "high",
        }
    ],
    "suspicious_resources": [
        "Pod/demo/invoice-worker",
        "ConfigMap/demo/invoice-settings",
    ],
    "preliminary_assessment": (
        "Pod/demo/invoice-worker references missing ConfigMap key "
        "invoice-layout."
    ),
}

_NETWORK_REPORT: dict[str, Any] = {
    "agent": "networking",
    "network_findings": [
        {
            "target": "Service/demo/invoice-api:80",
            "protocol": "HTTP",
            "status": "passed",
            "details": "Service selector and targetPort match pod port 8080.",
            "evidence": ["Service/demo/invoice-api targets port 8080."],
        }
    ],
    "preliminary_assessment": (
        "No networking anomaly explains the worker startup failure."
    ),
}

_EVENTS_REPORT: dict[str, Any] = {
    "agent": "events",
    "log_findings": [
        {
            "source": "Pod/demo/invoice-worker",
            "level": "error",
            "summary": "Missing config key invoice-layout.",
        }
    ],
    "significant_events": [
        {
            "reason": "Failed",
            "involved_object": "Pod/demo/invoice-worker",
            "message": (
                "Error: couldn't find key invoice-layout in ConfigMap "
                "demo/invoice-settings."
            ),
        }
    ],
    "runtime_failure_mode": "CreateContainerConfigError",
    "preliminary_assessment": (
        "Container creation failed due to missing ConfigMap key."
    ),
}

_TELEMETRY_REPORT: dict[str, Any] = {
    "agent": "telemetry",
    "resource_findings": [
        {
            "metric_name": "pod_metrics",
            "observed_value": "uncollected",
            "limit_value": None,
            "status": "uncollected",
            "analysis": "No pod metrics were reported for Pending pod.",
        }
    ],
    "throttling_detected": False,
    "saturation_identified": None,
    "preliminary_assessment": (
        "No CPU or memory saturation caused this failure."
    ),
}


def _rca_report_json(mode_label: str) -> str:
    return json.dumps(
        {
            "cause": (
                f"ConfigMap/demo/invoice-settings is missing key "
                f"invoice-layout ({mode_label})."
            ),
            "causal_chain": (
                "Pod/demo/invoice-worker mounts key invoice-layout from "
                "ConfigMap/demo/invoice-settings -> kubelet fails with "
                "CreateContainerConfigError."
            ),
            "supporting_evidence": [
                (
                    "Pod/demo/invoice-worker spec.volumes[0] references "
                    "ConfigMap invoice-settings key invoice-layout."
                ),
                (
                    "ConfigMap/demo/invoice-settings only defines key "
                    "output_format."
                ),
                (
                    "Event Failed: couldn't find key invoice-layout in "
                    "ConfigMap demo/invoice-settings."
                ),
            ],
            "remediation": (
                "Add the invoice-layout key to "
                "ConfigMap/demo/invoice-settings."
            ),
            "recovery_check": (
                "Verify Pod/demo/invoice-worker transitions to Running and "
                "Ready."
            ),
        }
    )


def write_mock_kubeconfig(path: Path, *, server_url: str) -> Path:
    """Write a kubeconfig targeting the local mock Kubernetes server."""
    content = (
        "apiVersion: v1\n"
        "kind: Config\n"
        "clusters:\n"
        "- name: mock-cluster\n"
        "  cluster:\n"
        f"    server: {server_url}\n"
        "users:\n"
        "- name: mock-user\n"
        "  user:\n"
        "    token: mock-k8s-token\n"
        "contexts:\n"
        "- name: mock-context\n"
        "  context:\n"
        "    cluster: mock-cluster\n"
        "    user: mock-user\n"
        "current-context: mock-context\n"
    )
    path.write_text(content, encoding="utf-8")
    path.chmod(0o644)
    return path


class MockUpstreamState:
    """Thread-safe call counters and redaction tracking."""

    def __init__(self, canary: str) -> None:
        self.canary = canary
        self._lock = threading.Lock()
        self.canary_leaked = False
        self.openai_roles: dict[str, int] = {
            "quick": 0,
            "balanced": 0,
            "mas_configuration": 0,
            "mas_networking": 0,
            "mas_events": 0,
            "mas_telemetry": 0,
            "mas_synthesizer": 0,
        }
        self.mas_synthesizer_agents: list[str] = []
        self.k8s_reads: dict[str, int] = {
            "pods": 0,
            "configmaps": 0,
            "services": 0,
            "events": 0,
            "logs": 0,
            "metrics": 0,
        }

    def record_k8s(self, resource: str) -> None:
        with self._lock:
            self.k8s_reads[resource] = self.k8s_reads.get(resource, 0) + 1

    def record_openai(
        self,
        role: str,
        raw_body: str,
        synthesizer_agents: list[str] | None = None,
    ) -> None:
        with self._lock:
            if self.canary and self.canary in raw_body:
                self.canary_leaked = True
            self.openai_roles[role] = self.openai_roles.get(role, 0) + 1
            if synthesizer_agents is not None:
                self.mas_synthesizer_agents = list(synthesizer_agents)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "canary_leaked": self.canary_leaked,
                "openai_roles": dict(self.openai_roles),
                "mas_synthesizer_agents": list(self.mas_synthesizer_agents),
                "k8s_reads": dict(self.k8s_reads),
            }


def _build_handler(state: MockUpstreamState) -> type[BaseHTTPRequestHandler]:
    class _MockUpstreamHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, data: dict[str, Any]) -> None:
            raw = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _send_text(self, status: int, text: str) -> None:
            raw = text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if path == "/healthz":
                self._send_json(200, {"status": "ok"})
                return
            if path == "/stats":
                self._send_json(200, state.snapshot())
                return

            parts = [p for p in path.split("/") if p]
            if (
                len(parts) == 5
                and parts[0] == "api"
                and parts[1] == "v1"
                and parts[2] == "namespaces"
            ):
                ns, resource = parts[3], parts[4]
                if resource == "pods":
                    state.record_k8s("pods")
                    self._send_json(200, _pod_list(ns, state.canary))
                    return
                if resource == "configmaps":
                    state.record_k8s("configmaps")
                    self._send_json(200, _configmap_list(ns))
                    return
                if resource == "services":
                    state.record_k8s("services")
                    self._send_json(200, _service_list(ns))
                    return
                if resource == "events":
                    state.record_k8s("events")
                    self._send_json(200, _event_list(ns))
                    return

            if (
                len(parts) == 7
                and parts[0] == "api"
                and parts[1] == "v1"
                and parts[2] == "namespaces"
                and parts[4] == "pods"
                and parts[6] == "log"
            ):
                state.record_k8s("logs")
                self._send_text(
                    200,
                    f"Authorization: Bearer {state.canary}\n"
                    "Missing config key invoice-layout\n",
                )
                return

            if (
                len(parts) == 6
                and parts[0] == "apis"
                and parts[1] == "metrics.k8s.io"
                and parts[2] == "v1beta1"
                and parts[3] == "namespaces"
                and parts[5] == "pods"
            ):
                state.record_k8s("metrics")
                self._send_json(
                    200,
                    {
                        "apiVersion": "metrics.k8s.io/v1beta1",
                        "kind": "PodMetricsList",
                        "items": [],
                    },
                )
                return

            self._send_json(404, {"detail": f"Unhandled GET {path}"})

        def do_POST(self) -> None:
            path = urlsplit(self.path).path
            if path != "/v1/chat/completions":
                self._send_json(404, {"detail": f"Unhandled POST {path}"})
                return

            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length).decode("utf-8")
            payload = json.loads(raw_body)
            messages = payload.get("messages", [])
            system_prompt = (
                messages[0].get("content", "") if len(messages) > 0 else ""
            )
            user_prompt = (
                messages[1].get("content", "") if len(messages) > 1 else ""
            )
            model = payload.get("model", "mock-model")

            role, content, synth_agents = _route_completion(
                system_prompt, user_prompt
            )
            state.record_openai(role, raw_body, synth_agents)

            self._send_json(
                200,
                {
                    "id": f"chatcmpl-mock-{role}",
                    "object": "chat.completion",
                    "created": 1700000000,
                    "model": model,
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": content,
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 120,
                        "completion_tokens": 60,
                        "total_tokens": 180,
                    },
                },
            )

        def log_message(self, format: str, *args: Any) -> None:
            return None

    return _MockUpstreamHandler


def _route_completion(
    system_prompt: str,
    user_prompt: str,
) -> tuple[str, str, list[str] | None]:
    if "You are the Kubernetes Configuration Specialist" in system_prompt:
        return "mas_configuration", json.dumps(_CONFIG_REPORT), None
    if "You are the Kubernetes Networking Specialist" in system_prompt:
        return "mas_networking", json.dumps(_NETWORK_REPORT), None
    if "You are the Kubernetes Events Specialist" in system_prompt:
        return "mas_events", json.dumps(_EVENTS_REPORT), None
    if "You are the Kubernetes Telemetry Specialist" in system_prompt:
        return "mas_telemetry", json.dumps(_TELEMETRY_REPORT), None
    if "You are the Report Synthesizer" in system_prompt:
        parsed = json.loads(user_prompt)
        agents = [
            report["agent"]
            for report in parsed.get("agent_reports", [])
            if isinstance(report, dict) and "agent" in report
        ]
        return "mas_synthesizer", _rca_report_json("deep"), agents
    if "You are a Senior Site Reliability Engineer" in system_prompt:
        return "balanced", _rca_report_json("balanced"), None
    return (
        "quick",
        (
            "Root cause: ConfigMap invoice-settings is missing key "
            "invoice-layout required by Pod invoice-worker."
        ),
        None,
    )


def _pod_list(namespace: str, canary: str) -> dict[str, Any]:
    return {
        "apiVersion": "v1",
        "kind": "PodList",
        "items": [
            {
                "apiVersion": "v1",
                "kind": "Pod",
                "metadata": {
                    "name": "invoice-worker",
                    "namespace": namespace,
                },
                "spec": {
                    "containers": [
                        {
                            "name": "worker",
                            "image": "example.invalid/invoice-worker:1.0",
                            "env": [
                                {"name": "API_TOKEN", "value": canary},
                            ],
                        }
                    ],
                    "volumes": [
                        {
                            "name": "settings",
                            "configMap": {
                                "name": "invoice-settings",
                                "items": [
                                    {
                                        "key": "invoice-layout",
                                        "path": "layout.yaml",
                                    }
                                ],
                            },
                        }
                    ],
                },
                "status": {
                    "phase": "Pending",
                    "containerStatuses": [
                        {
                            "name": "worker",
                            "image": "example.invalid/invoice-worker:1.0",
                            "imageID": "",
                            "ready": False,
                            "restartCount": 0,
                            "state": {
                                "waiting": {
                                    "reason": "CreateContainerConfigError",
                                }
                            },
                        }
                    ],
                },
            }
        ],
    }


def _configmap_list(namespace: str) -> dict[str, Any]:
    return {
        "apiVersion": "v1",
        "kind": "ConfigMapList",
        "items": [
            {
                "apiVersion": "v1",
                "kind": "ConfigMap",
                "metadata": {
                    "name": "invoice-settings",
                    "namespace": namespace,
                },
                "data": {"output_format": "pdf"},
            }
        ],
    }


def _service_list(namespace: str) -> dict[str, Any]:
    return {
        "apiVersion": "v1",
        "kind": "ServiceList",
        "items": [
            {
                "apiVersion": "v1",
                "kind": "Service",
                "metadata": {
                    "name": "invoice-api",
                    "namespace": namespace,
                },
                "spec": {
                    "ports": [{"port": 80, "targetPort": 8080}],
                },
            }
        ],
    }


def _event_list(namespace: str) -> dict[str, Any]:
    return {
        "apiVersion": "v1",
        "kind": "EventList",
        "items": [
            {
                "apiVersion": "v1",
                "kind": "Event",
                "metadata": {
                    "name": "invoice-worker.failed",
                    "namespace": namespace,
                },
                "reason": "Failed",
                "type": "Warning",
                "message": (
                    "Error: couldn't find key invoice-layout in ConfigMap "
                    f"{namespace}/invoice-settings"
                ),
                "involvedObject": {
                    "kind": "Pod",
                    "name": "invoice-worker",
                    "namespace": namespace,
                },
            }
        ],
    }


def create_mock_upstream_server(
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    canary: str = DEFAULT_CANARY,
) -> ThreadingHTTPServer:
    """Create a threaded HTTP server mocking Kubernetes and OpenAI."""
    state = MockUpstreamState(canary=canary)
    return ThreadingHTTPServer((host, port), _build_handler(state))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run offline mock Kubernetes + OpenAI upstream server."
    )
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--canary", default=DEFAULT_CANARY)
    args = parser.parse_args()

    server = create_mock_upstream_server(
        host=args.host,
        port=args.port,
        canary=args.canary,
    )

    def _stop(_signum: int, _frame: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _stop)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
