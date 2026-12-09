"""Read-only, namespace-scoped evidence collection."""

from collections.abc import Callable, Iterable, Mapping
from datetime import date
import logging
import re
from typing import Any

from rcannon.contracts import is_kubernetes_namespace
from rcannon.observability import stage


EVIDENCE_CRITERIA = ("manifests", "events", "logs", "metrics", "checks")
_REQUEST_TIMEOUT = (3, 10)
_REDACTED = "[REDACTED]"
_CREDENTIAL_KEYS = (
    "password", "passwd", "token", "authorization", "cookie", "apikey",
    "secret", "privatekey", "secretaccesskey",
)
_HEADER = re.compile(
    r"(?im)(\b(?:authorization|cookie|set-cookie)[ \t]*:[ \t]*)[^\r\n]+"
)
_ASSIGNMENT = re.compile(
    r"""(?ix)
    (\b[\w-]*(?:password|passwd|token|api[_-]?key|secret|authorization|cookie)
    ["']?[ \t]*[:=][ \t]*)
    (?P<value>"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'
    |[^\s,;&}\]]+)"""
)
_BEARER = re.compile(r"(?i)(\bBearer\s+)[A-Za-z0-9._~+/=-]+")
_URL_USERINFO = re.compile(r"(://)[^/\s@]+@")
_PRIVATE_KEY = re.compile(
    r"-----BEGIN [^-\r\n]*PRIVATE KEY-----.*?"
    r"(?:-----END [^-\r\n]*PRIVATE KEY-----|\Z)", re.DOTALL
)

Record = dict[str, Any]
logger = logging.getLogger(__name__)


class EvidenceReadError(RuntimeError):
    """Report the read failure without including the API body."""


def _read(
    category: str,
    operation: Callable[..., Any],
    *,
    namespace: str,
    allow_missing: tuple[int, ...] = (),
    **kwargs: Any,
) -> Any:
    try:
        with stage("k8s.api.read", peer="kubernetes-api"):
            return operation(
                namespace=namespace, _request_timeout=_REQUEST_TIMEOUT,
                **kwargs,
            )
    except Exception as error:
        status = getattr(error, "status", None)
        if type(status) is int:
            if status in allow_missing:
                return None
            detail = f"HTTP {status}"
            logger.error(
                "Kubernetes evidence read failed category=%s namespace=%s "
                "detail=%s",
                category,
                namespace,
                detail,
            )
        else:
            detail = "request failed"
            logger.error(
                "Kubernetes evidence read failed category=%s namespace=%s "
                "detail=%s error_type=%s",
                category,
                namespace,
                detail,
                type(error).__name__,
            )
        raise EvidenceReadError(f"Kubernetes {category}: {detail}") from None


def _redact_text(value: str) -> str:
    value = _PRIVATE_KEY.sub(_REDACTED, value)
    value = _HEADER.sub(r"\g<1>" + _REDACTED, value)
    value = _BEARER.sub(r"\g<1>" + _REDACTED, value)
    value = _URL_USERINFO.sub(r"\g<1>" + _REDACTED + "@", value)
    return _ASSIGNMENT.sub(_redact_assignment, value)


def _redact_assignment(match: re.Match[str]) -> str:
    quote = match["value"][0]
    if quote in ("\"", "'"):
        return f"{match[1]}{quote}{_REDACTED}{quote}"
    return f"{match[1]}{_REDACTED}"


def _credential_key(key: str) -> bool:
    return re.sub(r"[^a-z0-9]", "", key.lower()).endswith(_CREDENTIAL_KEYS)


def _redact(value: Any) -> Any:
    if isinstance(value, Mapping):
        result = {}
        for key, item in value.items():
            safe_key = _redact_text(key)
            if _credential_key(key):
                result[safe_key] = _REDACTED
            elif key == "env" and isinstance(item, list):
                result[safe_key] = [
                    _redact({**entry, "value": _REDACTED})
                    if isinstance(entry, Mapping) and "value" in entry
                    else _redact(entry)
                    for entry in item
                ]
            elif key == "annotations" and isinstance(item, Mapping):
                result[safe_key] = {
                    _redact_text(name): _REDACTED for name in item
                }
            elif key in ("command", "args") and isinstance(item, list):
                result[safe_key] = _redact_arguments(item)
            else:
                result[safe_key] = _redact(item)
        return result
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    if isinstance(value, str):
        return _redact_text(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def _redact_arguments(arguments: list[str]) -> list[str]:
    result = []
    hide_next = False
    for argument in arguments:
        if hide_next:
            result.append(_REDACTED)
            hide_next = False
            continue
        flag, separator, _ = argument.partition("=")
        sensitive = flag.startswith("-") and _credential_key(flag)
        if sensitive and separator:
            result.append(f"{flag}={_REDACTED}")
        else:
            result.append(_redact_text(argument))
        hide_next = sensitive and not separator
    return result


def count_redacted_records(snapshot: Mapping[str, list[Record]]) -> int:
    """Count evidence records containing a redaction marker."""
    def contains_marker(value: Any) -> bool:
        if isinstance(value, str):
            return _REDACTED in value
        if isinstance(value, Mapping):
            return any(
                contains_marker(key) or contains_marker(item)
                for key, item in value.items()
            )
        if isinstance(value, list):
            return any(contains_marker(item) for item in value)
        return False

    return sum(
        contains_marker(record)
        for records in snapshot.values() if isinstance(records, list)
        for record in records
    )


def _records(
    response: Any,
    api: Any,
    namespace: str,
    *,
    category: str = "unknown",
) -> list[Record]:
    if response is None:
        return []
    items = response.get("items") if isinstance(response, Mapping) else (
        response.items
    )
    api_client = getattr(api, "api_client", None)
    records = []
    skipped = 0
    for item in items or []:
        if isinstance(item, Mapping):
            record = dict(item)
        elif api_client is not None:
            record = api_client.sanitize_for_serialization(item)
        else:
            record = item.to_dict()
        item_namespace = (record.get("metadata") or {}).get("namespace")
        if item_namespace in (namespace, None):
            records.append(dict(record))
        else:
            skipped += 1
    if skipped > 0:
        logger.warning(
            "Kubernetes evidence filtered category=%s namespace=%s skipped=%d",
            category,
            namespace,
            skipped,
        )
    return records


def _manifests(
    core_api: Any, namespace: str, pods: list[Record]
) -> list[Record]:
    manifests = [
        {**pod, "apiVersion": pod.get("apiVersion") or "v1", "kind": "Pod"}
        for pod in pods
    ]
    for kind, operation in (
        ("ConfigMap", core_api.list_namespaced_config_map),
        ("Service", core_api.list_namespaced_service),
    ):
        response = _read("manifests", operation, namespace=namespace)
        for record in _records(
            response, core_api, namespace, category="manifests"
        ):
            if kind == "ConfigMap":
                # Preserve the available keys for reference diagnostics.
                for field in ("data", "binaryData", "binary_data"):
                    if isinstance(record.get(field), Mapping):
                        record[field] = {
                            key: _REDACTED for key in record[field]
                        }
            record["apiVersion"] = record.get("apiVersion") or "v1"
            record["kind"] = kind
            manifests.append(record)
    return manifests


def _pod_field(record: Record, snake_case: str) -> Any:
    """Accept serialized models and Kubernetes API field names."""
    prefix, *words = snake_case.split("_")
    camel_case = prefix + "".join(word.title() for word in words)
    return record.get(camel_case, record.get(snake_case))


def _logs(core_api: Any, namespace: str, pods: list[Record]) -> list[Record]:
    logs = []
    unavailable = 0
    for pod in pods:
        name = (pod.get("metadata") or {}).get("name")
        if not name:
            continue
        spec = pod.get("spec") or {}
        status = pod.get("status") or {}
        for containers, statuses in (
            ("containers", "container_statuses"),
            ("init_containers", "init_container_statuses"),
            ("ephemeral_containers", "ephemeral_container_statuses"),
        ):
            restarted = {
                entry["name"] for entry in (_pod_field(status, statuses) or [])
                if entry.get("name")
                and (_pod_field(entry, "restart_count") or 0) > 0
            }
            for container in (_pod_field(spec, containers) or []):
                container_name = container.get("name")
                if not container_name:
                    continue
                attempts = (False, True) if container_name in restarted else (
                    False,
                )
                for previous in attempts:
                    message = _read(
                        "logs", core_api.read_namespaced_pod_log,
                        namespace=namespace, name=name,
                        container=container_name, previous=previous,
                        tail_lines=100, limit_bytes=8192,
                        allow_missing=(400, 404),
                    )
                    if message is None:
                        unavailable += 1
                    elif message:
                        logs.append({
                            "source": f"Pod/{namespace}/{name}",
                            "container": container_name,
                            "previous": previous,
                            "message": message,
                        })
    if unavailable > 0:
        logger.warning(
            "Kubernetes evidence partial category=logs namespace=%s "
            "unavailable=%d",
            namespace,
            unavailable,
        )
    return logs


def _checks(namespace: str, pods: list[Record]) -> list[Record]:
    """Collect reported Pod status without issuing active probes."""
    checks = []
    for pod in pods:
        name = (pod.get("metadata") or {}).get("name")
        status = pod.get("status") or {}
        if name and status:
            checks.append({
                "target": f"Pod/{namespace}/{name}",
                "type": "pod_status",
                "result": status,
            })
    return checks


def collect_evidence(
    *,
    namespace: str,
    criteria: Iterable[str],
    core_api: Any,
    custom_api: Any,
) -> dict[str, list[Record]]:
    """Collect requested evidence with caller-configured clients."""
    if not is_kubernetes_namespace(namespace):
        logger.warning(
            "Kubernetes evidence request rejected reason=invalid_namespace"
        )
        raise ValueError("Invalid Kubernetes namespace.")
    requested = tuple(dict.fromkeys(criteria))
    if any(criterion not in EVIDENCE_CRITERIA for criterion in requested):
        logger.warning(
            "Kubernetes evidence request rejected reason=unknown_criterion"
        )
        raise ValueError("Unknown evidence criterion.")

    pods = []
    if any(key in requested for key in ("manifests", "logs", "checks")):
        response = _read("pods", core_api.list_namespaced_pod,
                         namespace=namespace)
        pods = _records(response, core_api, namespace, category="pods")

    snapshot = {}
    for criterion in requested:
        if criterion == "manifests":
            records = _manifests(core_api, namespace, pods)
        elif criterion == "events":
            response = _read(
                "events", core_api.list_namespaced_event, namespace=namespace
            )
            records = _records(
                response, core_api, namespace, category="events"
            )
        elif criterion == "logs":
            records = _logs(core_api, namespace, pods)
        elif criterion == "metrics":
            response = _read(
                "metrics", custom_api.list_namespaced_custom_object,
                namespace=namespace, group="metrics.k8s.io",
                version="v1beta1", plural="pods", allow_missing=(404,),
            )
            if response is None:
                logger.warning(
                    "Kubernetes evidence partial category=metrics "
                    "namespace=%s reason=metrics_api_unavailable",
                    namespace,
                )
            records = _records(
                response, custom_api, namespace, category="metrics"
            )
        else:
            records = _checks(namespace, pods)
        snapshot[criterion] = _redact(records)
    return snapshot
