"""Deterministic zero-token supporting evidence table extractor."""

from collections.abc import Mapping
import json
import re
from typing import Any

from rcannon.contracts import (
    EvidenceRow,
    EvidenceRowType,
    EvidenceSnapshot,
    RCAReport,
)
from rcannon.evidence import _redact, _redact_text


_MAX_ROWS = 15
_MAX_EXCERPT_LEN = 280
_TYPE_ORDER: dict[EvidenceRowType, int] = {
    "Pod Status": 0,
    "Event": 1,
    "Log": 2,
    "Manifest": 3,
    "Metric": 4,
    "Check": 5,
}
_ERROR_LOG_RE = re.compile(
    r"\b(fatal|panic|error|exception|fail|failed|refused|denied|timeout|"
    r"oom|killed|crash|warn|warning)\b",
    re.IGNORECASE,
)


def _field(record: Mapping[str, Any], camel: str, snake: str) -> Any:
    if camel in record:
        return record[camel]
    return record.get(snake)


def _truncate(text: str, limit: int = _MAX_EXCERPT_LEN) -> str:
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 3].rstrip() + "..."


def _safe_excerpt(text: str) -> str:
    return _truncate(_redact_text(text))


def _mentions_name(text: str, name: str) -> bool:
    if not text or not name:
        return False
    pattern = re.compile(
        r"(?<![a-z0-9_-])" + re.escape(name) + r"(?![a-z0-9_-])",
        re.IGNORECASE,
    )
    return pattern.search(text) is not None


def _extract_resource_name(resource_ref: str) -> str:
    return resource_ref.rsplit("/", 1)[-1]


def _normalize_ref(raw: str) -> str:
    parts = raw.split("/")
    if len(parts) == 3:
        return f"{parts[0]}/{parts[2]}"
    return raw


def _is_pod_unhealthy(pod: Mapping[str, Any]) -> bool:
    status = pod.get("status")
    if not isinstance(status, Mapping):
        return False
    phase = str(status.get("phase") or "")
    if phase and phase not in ("Running", "Succeeded"):
        return True
    for key_camel, key_snake in (
        ("containerStatuses", "container_statuses"),
        ("initContainerStatuses", "init_container_statuses"),
    ):
        entries = _field(status, key_camel, key_snake)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("ready") is False:
                return True
            restarts = _field(entry, "restartCount", "restart_count") or 0
            if isinstance(restarts, int) and restarts > 0:
                return True
            state = entry.get("state")
            if isinstance(state, Mapping) and (
                "waiting" in state or "terminated" in state
            ):
                return True
    return False


def _format_pod_status(pod: Mapping[str, Any]) -> str | None:
    status = pod.get("status")
    if not isinstance(status, Mapping):
        return None
    parts: list[str] = []
    phase = status.get("phase")
    if isinstance(phase, str) and phase:
        parts.append(f"phase={phase}")
    for key_camel, key_snake in (
        ("containerStatuses", "container_statuses"),
        ("initContainerStatuses", "init_container_statuses"),
    ):
        entries = _field(status, key_camel, key_snake)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            cname = str(entry.get("name") or "container")
            details: list[str] = []
            state = entry.get("state")
            if isinstance(state, Mapping):
                for phase_key in ("waiting", "terminated"):
                    st = state.get(phase_key)
                    if isinstance(st, Mapping):
                        reason = st.get("reason")
                        msg = st.get("message")
                        if reason and msg:
                            details.append(f"{reason} ({msg})")
                        elif reason:
                            details.append(str(reason))
            restarts = _field(entry, "restartCount", "restart_count")
            if isinstance(restarts, int) and restarts > 0:
                details.append(f"restarts={restarts}")
            if entry.get("ready") is False and not details:
                details.append("ready=false")
            if details:
                parts.append(f"{cname}: {', '.join(details)}")
    if not parts:
        return None
    return _safe_excerpt("; ".join(parts))


def _format_manifest(resource: Mapping[str, Any]) -> str | None:
    kind = str(resource.get("kind") or "")
    safe_res = _redact(resource)
    if not isinstance(safe_res, Mapping):
        return None
    spec = safe_res.get("spec")
    spec_map = spec if isinstance(spec, Mapping) else {}

    if kind == "ConfigMap":
        data = safe_res.get("data")
        if isinstance(data, Mapping):
            keys = ", ".join(sorted(str(k) for k in data.keys()))
            return _safe_excerpt(
                f"data keys: [{keys}]" if keys else "data keys: []"
            )
    if kind == "Service":
        parts: list[str] = []
        if isinstance(spec_map.get("selector"), Mapping):
            parts.append(
                f"selector={json.dumps(spec_map['selector'], sort_keys=True)}"
            )
        if isinstance(spec_map.get("ports"), list):
            parts.append(f"ports={json.dumps(spec_map['ports'])}")
        if parts:
            return _safe_excerpt("; ".join(parts))
    if kind == "NetworkPolicy":
        return _safe_excerpt(json.dumps(spec_map, sort_keys=True))
    if kind == "Pod":
        containers = spec_map.get("containers")
        if isinstance(containers, list) and containers:
            summaries: list[str] = []
            for ctr in containers:
                if not isinstance(ctr, Mapping):
                    continue
                cname = ctr.get("name") or "container"
                image = ctr.get("image")
                item = f"{cname}"
                if image:
                    item += f" image={image}"
                if ctr.get("resources"):
                    item += (
                        " resources="
                        + json.dumps(ctr["resources"], sort_keys=True)
                    )
                summaries.append(item)
            if summaries:
                return _safe_excerpt("; ".join(summaries))
    if spec_map:
        return _safe_excerpt(json.dumps(spec_map, sort_keys=True))
    return None


def _pick_log_excerpt(
    container: str, previous: bool, message: str
) -> str | None:
    lines = [line.strip() for line in message.splitlines() if line.strip()]
    if not lines:
        return None
    error_lines = [line for line in lines if _ERROR_LOG_RE.search(line)]
    chosen = error_lines[-2:] if error_lines else lines[-2:]
    prefix = f"{container} (previous): " if previous else f"{container}: "
    return _safe_excerpt(prefix + " | ".join(chosen))


def _format_metric(record: Mapping[str, Any]) -> str | None:
    containers = record.get("containers")
    if not isinstance(containers, list) or not containers:
        return None
    parts: list[str] = []
    for ctr in containers:
        if not isinstance(ctr, Mapping):
            continue
        cname = str(ctr.get("name") or "container")
        usage = ctr.get("usage")
        if isinstance(usage, Mapping):
            metrics = ", ".join(
                f"{k}={v}" for k, v in sorted(usage.items())
            )
            if metrics:
                parts.append(f"{cname}: {metrics}")
    if not parts:
        return None
    return _safe_excerpt("; ".join(parts))


def _format_check(record: Mapping[str, Any]) -> str | None:
    check_type = str(record.get("type") or "check")
    result = _redact(record.get("result"))
    if isinstance(result, Mapping):
        summary = json.dumps(result, sort_keys=True)
    elif result is not None:
        summary = str(result)
    else:
        return None
    return _safe_excerpt(f"{check_type}: {summary}")


def build_evidence_rows(
    snapshot: EvidenceSnapshot, report: RCAReport
) -> list[EvidenceRow] | None:
    """Extract deterministic, redacted verbatim proof rows."""
    report_text = "\n".join(
        [report.cause, report.causal_chain, *report.supporting_evidence]
    )

    implicated_names: set[str] = set()
    for resource in snapshot.resources:
        if not isinstance(resource, Mapping):
            continue
        meta = resource.get("metadata")
        meta_map = meta if isinstance(meta, Mapping) else {}
        name = meta_map.get("name") or resource.get("name")
        if isinstance(name, str) and _mentions_name(report_text, name):
            implicated_names.add(name)

    for event in snapshot.events:
        if not isinstance(event, Mapping):
            continue
        inv = _field(event, "involvedObject", "involved_object")
        ename: str | None = None
        if isinstance(inv, Mapping) and isinstance(inv.get("name"), str):
            ename = inv["name"]
        elif isinstance(inv, str) and "/" in inv:
            ename = inv.rsplit("/", 1)[-1]
        if ename and _mentions_name(report_text, ename):
            implicated_names.add(ename)

    def _is_relevant(name: str, *, fallback_match: bool) -> bool:
        if implicated_names:
            return name in implicated_names
        return fallback_match

    candidates: list[EvidenceRow] = []

    for resource in snapshot.resources:
        if not isinstance(resource, Mapping):
            continue
        kind = resource.get("kind")
        meta = resource.get("metadata")
        meta_map = meta if isinstance(meta, Mapping) else {}
        name = meta_map.get("name") or resource.get("name")
        if not isinstance(kind, str) or not isinstance(name, str):
            continue
        if not kind.strip() or not name.strip():
            continue
        ref = f"{kind}/{name}"
        unhealthy = kind == "Pod" and _is_pod_unhealthy(resource)
        if not _is_relevant(name, fallback_match=unhealthy):
            continue
        if kind == "Pod":
            pod_status = _format_pod_status(resource)
            if pod_status:
                candidates.append(
                    EvidenceRow(
                        type="Pod Status", resource=ref, excerpt=pod_status
                    )
                )
        manifest_excerpt = _format_manifest(resource)
        if manifest_excerpt:
            candidates.append(
                EvidenceRow(
                    type="Manifest", resource=ref, excerpt=manifest_excerpt
                )
            )

    for event in snapshot.events:
        if not isinstance(event, Mapping):
            continue
        inv = _field(event, "involvedObject", "involved_object")
        ref = "Cluster/event"
        ename = ""
        if isinstance(inv, Mapping):
            ekind = inv.get("kind") or "Resource"
            raw_name = inv.get("name") or ""
            if isinstance(raw_name, str) and raw_name:
                ref = f"{ekind}/{raw_name}"
                ename = raw_name
        elif isinstance(inv, str) and inv.strip():
            ref = _normalize_ref(inv.strip())
            ename = _extract_resource_name(ref)
        ev_type = str(event.get("type") or "").strip()
        is_warn = ev_type.lower() == "warning"
        if not _is_relevant(ename, fallback_match=is_warn or not ename):
            continue
        reason = str(event.get("reason") or "").strip()
        message = str(event.get("message") or "").strip()
        header = " ".join(part for part in (ev_type, reason) if part)
        raw_text = f"{header}: {message}" if header and message else (
            message or header
        )
        if raw_text:
            candidates.append(
                EvidenceRow(
                    type="Event",
                    resource=ref,
                    excerpt=_safe_excerpt(raw_text),
                )
            )

    for log_entry in snapshot.logs:
        if not isinstance(log_entry, Mapping):
            continue
        source = str(log_entry.get("source") or "Pod/unknown").strip()
        ref = _normalize_ref(source)
        ename = _extract_resource_name(ref)
        if not _is_relevant(ename, fallback_match=True):
            continue
        container = str(log_entry.get("container") or "container")
        previous = bool(log_entry.get("previous", False))
        message = str(log_entry.get("message") or "")
        excerpt = _pick_log_excerpt(container, previous, message)
        if excerpt:
            candidates.append(
                EvidenceRow(type="Log", resource=ref, excerpt=excerpt)
            )

    for metric in snapshot.metrics:
        if not isinstance(metric, Mapping):
            continue
        meta = metric.get("metadata")
        meta_map = meta if isinstance(meta, Mapping) else {}
        name = meta_map.get("name") or metric.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        if not _is_relevant(name, fallback_match=False):
            continue
        excerpt = _format_metric(metric)
        if excerpt:
            candidates.append(
                EvidenceRow(
                    type="Metric", resource=f"Pod/{name}", excerpt=excerpt
                )
            )

    for check in snapshot.checks:
        if not isinstance(check, Mapping):
            continue
        target = str(check.get("target") or "Check/target").strip()
        ref = _normalize_ref(target)
        ename = _extract_resource_name(ref)
        if not _is_relevant(ename, fallback_match=False):
            continue
        excerpt = _format_check(check)
        if excerpt:
            candidates.append(
                EvidenceRow(type="Check", resource=ref, excerpt=excerpt)
            )

    if not candidates:
        return None

    deduped: list[EvidenceRow] = []
    seen: set[tuple[str, str, str]] = set()
    for row in candidates:
        key = (row.type, row.resource, row.excerpt)
        if key not in seen:
            seen.add(key)
            deduped.append(row)

    deduped.sort(
        key=lambda row: (
            0
            if _mentions_name(
                report.cause, _extract_resource_name(row.resource)
            )
            else 1,
            _TYPE_ORDER[row.type],
            row.resource,
            row.excerpt,
        )
    )
    return deduped[:_MAX_ROWS]
