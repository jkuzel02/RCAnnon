"""Deterministic zero-token Kubernetes topology builder."""

from collections.abc import Mapping
import re
from typing import Any

from rcannon.contracts import (
    EvidenceSnapshot,
    RCAReport,
    TopologyDiagram,
    TopologyEdge,
    TopologyNode,
    TopologyStatus,
)


_KNOWN_KINDS = (
    "Ingress",
    "Service",
    "NetworkPolicy",
    "Deployment",
    "ReplicaSet",
    "StatefulSet",
    "DaemonSet",
    "Job",
    "CronJob",
    "Pod",
    "ConfigMap",
    "Secret",
    "PersistentVolumeClaim",
    "ServiceAccount",
    "Role",
    "RoleBinding",
    "ClusterRole",
    "ClusterRoleBinding",
    "Node",
    "Namespace",
)
_KIND_ORDER = {kind: idx for idx, kind in enumerate(_KNOWN_KINDS)}
_STATUS_ORDER: dict[TopologyStatus, int] = {
    "fault": 0,
    "warning": 1,
    "healthy": 2,
}
_FAULT_REASONS = frozenset({
    "CrashLoopBackOff",
    "ImagePullBackOff",
    "ErrImagePull",
    "CreateContainerConfigError",
    "CreateContainerError",
    "InvalidImageName",
    "OOMKilled",
    "RunContainerError",
    "Error",
    "Failed",
})
_OBJECT_REF_RE = re.compile(
    r"\b(" + "|".join(_KNOWN_KINDS) + r")/([a-z0-9](?:[a-z0-9._-]{0,251}"
    r"[a-z0-9])?)\b"
)
_MAX_NODES = 20


def _field(record: Mapping[str, Any], camel: str, snake: str) -> Any:
    if camel in record:
        return record[camel]
    return record.get(snake)


def _node_id(kind: str, name: str) -> str:
    return f"{kind}/{name}"


def _upgrade_status(
    current: TopologyStatus | None, candidate: TopologyStatus
) -> TopologyStatus:
    if current is None:
        return candidate
    if _STATUS_ORDER[candidate] < _STATUS_ORDER[current]:
        return candidate
    return current


def _mentions_object(text: str, kind: str, name: str) -> bool:
    if not text:
        return False
    if _node_id(kind, name).lower() in text.lower():
        return True
    pattern = re.compile(
        r"(?<![a-z0-9_-])" + re.escape(name) + r"(?![a-z0-9_-])",
        re.IGNORECASE,
    )
    return pattern.search(text) is not None


def _pod_health_status(pod: Mapping[str, Any]) -> TopologyStatus:
    status = pod.get("status")
    if not isinstance(status, Mapping):
        return "healthy"
    phase = str(status.get("phase") or "")
    if phase in ("Failed", "Unknown"):
        return "fault"
    derived: TopologyStatus = "warning" if phase == "Pending" else "healthy"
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
            state = entry.get("state")
            if isinstance(state, Mapping):
                for phase_key in ("waiting", "terminated"):
                    detail = state.get(phase_key)
                    if isinstance(detail, Mapping):
                        reason = str(detail.get("reason") or "")
                        if reason in _FAULT_REASONS:
                            return "fault"
                        if reason:
                            derived = _upgrade_status(derived, "warning")
            last_state = entry.get("lastState") or entry.get("last_state")
            if isinstance(last_state, Mapping):
                terminated = last_state.get("terminated")
                if isinstance(terminated, Mapping):
                    reason = str(terminated.get("reason") or "")
                    if reason in _FAULT_REASONS:
                        return "fault"
            restarts = _field(entry, "restartCount", "restart_count") or 0
            if isinstance(restarts, int) and restarts > 0:
                derived = _upgrade_status(derived, "warning")
            if entry.get("ready") is False:
                derived = _upgrade_status(derived, "warning")
    return derived


def _selector_matches(
    selector: Mapping[str, Any], labels: Mapping[str, Any]
) -> bool:
    if not selector:
        return False
    return all(labels.get(k) == v for k, v in selector.items())


def build_topology(
    snapshot: EvidenceSnapshot, report: RCAReport
) -> TopologyDiagram | None:
    """Build a deterministic Kubernetes topology diagram."""
    nodes: dict[str, tuple[str, str]] = {}
    statuses: dict[str, TopologyStatus] = {}
    edges: set[tuple[str, str]] = set()
    pod_labels: dict[str, dict[str, Any]] = {}
    services: list[tuple[str, dict[str, Any]]] = []
    netpols: list[tuple[str, dict[str, Any] | None]] = []

    def _add_node(
        kind: str, name: str, status: TopologyStatus = "healthy"
    ) -> str:
        nid = _node_id(kind, name)
        nodes.setdefault(nid, (kind, name))
        statuses[nid] = _upgrade_status(statuses.get(nid), status)
        return nid

    for resource in snapshot.resources:
        if not isinstance(resource, Mapping):
            continue
        kind = resource.get("kind")
        metadata = resource.get("metadata")
        meta = metadata if isinstance(metadata, Mapping) else {}
        name = meta.get("name") or resource.get("name")
        if not isinstance(kind, str) or not kind.strip():
            continue
        if not isinstance(name, str) or not name.strip():
            continue
        spec = resource.get("spec")
        spec_map = spec if isinstance(spec, Mapping) else {}

        base_status: TopologyStatus = (
            _pod_health_status(resource) if kind == "Pod" else "healthy"
        )
        nid = _add_node(kind, name, base_status)

        owners = _field(meta, "ownerReferences", "owner_references")
        if isinstance(owners, list):
            for owner in owners:
                if not isinstance(owner, Mapping):
                    continue
                okind = owner.get("kind")
                oname = owner.get("name")
                if isinstance(okind, str) and isinstance(oname, str):
                    if okind.strip() and oname.strip():
                        oid = _add_node(okind, oname)
                        edges.add((oid, nid))

        if kind == "Pod":
            labels = meta.get("labels")
            if isinstance(labels, Mapping):
                pod_labels[nid] = dict(labels)
            _extract_pod_edges(nid, spec_map, _add_node, edges)
        elif kind == "Service":
            selector = spec_map.get("selector")
            if isinstance(selector, Mapping) and selector:
                services.append((nid, dict(selector)))
        elif kind == "Ingress":
            _extract_ingress_edges(nid, spec_map, _add_node, edges)
        elif kind == "NetworkPolicy":
            pod_sel = _field(spec_map, "podSelector", "pod_selector")
            if isinstance(pod_sel, Mapping):
                match_labels = _field(pod_sel, "matchLabels", "match_labels")
                if isinstance(match_labels, Mapping):
                    netpols.append((nid, dict(match_labels)))
                elif not pod_sel:
                    netpols.append((nid, {}))

    for svc_id, selector in services:
        for pod_id, labels in pod_labels.items():
            if _selector_matches(selector, labels):
                edges.add((svc_id, pod_id))

    for np_id, match_labels in netpols:
        for pod_id, labels in pod_labels.items():
            if match_labels == {} or (
                match_labels is not None
                and _selector_matches(match_labels, labels)
            ):
                edges.add((np_id, pod_id))

    for event in snapshot.events:
        if not isinstance(event, Mapping):
            continue
        inv = _field(event, "involvedObject", "involved_object")
        ekind: str | None = None
        ename: str | None = None
        if isinstance(inv, Mapping):
            raw_kind = inv.get("kind")
            raw_name = inv.get("name")
            if isinstance(raw_kind, str) and isinstance(raw_name, str):
                ekind, ename = raw_kind, raw_name
        elif isinstance(inv, str) and "/" in inv:
            ekind, ename = inv.split("/", 1)
        if ekind and ename:
            ev_type = str(event.get("type") or "")
            ev_status: TopologyStatus = (
                "warning" if ev_type.lower() == "warning" else "healthy"
            )
            _add_node(ekind, ename, ev_status)

    secondary_text = "\n".join(
        [report.causal_chain, *report.supporting_evidence]
    )
    for text, target_status in (
        (report.cause, "fault"),
        (secondary_text, "warning"),
    ):
        for match in _OBJECT_REF_RE.finditer(text):
            _add_node(match.group(1), match.group(2), target_status)

    for nid, (kind, name) in list(nodes.items()):
        if _mentions_object(report.cause, kind, name):
            statuses[nid] = _upgrade_status(statuses.get(nid), "fault")
        elif _mentions_object(secondary_text, kind, name):
            statuses[nid] = _upgrade_status(statuses.get(nid), "warning")

    if not nodes:
        return None

    sorted_ids = sorted(
        nodes.keys(),
        key=lambda nid: (
            _STATUS_ORDER[statuses[nid]],
            _KIND_ORDER.get(nodes[nid][0], len(_KNOWN_KINDS)),
            nodes[nid][1],
        ),
    )[:_MAX_NODES]
    kept = set(sorted_ids)

    diagram_nodes = [
        TopologyNode(
            id=nid,
            kind=nodes[nid][0],
            name=nodes[nid][1],
            status=statuses[nid],
        )
        for nid in sorted_ids
    ]
    diagram_edges = [
        TopologyEdge(
            source=src,
            target=dst,
            status=_upgrade_status(statuses[src], statuses[dst]),
        )
        for src, dst in sorted(edges)
        if src in kept and dst in kept and src != dst
    ]
    return TopologyDiagram(nodes=diagram_nodes, edges=diagram_edges)


def _extract_pod_edges(
    pod_id: str,
    spec: Mapping[str, Any],
    add_node: Any,
    edges: set[tuple[str, str]],
) -> None:
    containers: list[Any] = []
    for key_camel, key_snake in (
        ("containers", "containers"),
        ("initContainers", "init_containers"),
    ):
        items = _field(spec, key_camel, key_snake)
        if isinstance(items, list):
            containers.extend(items)

    for container in containers:
        if not isinstance(container, Mapping):
            continue
        env_from = _field(container, "envFrom", "env_from")
        if isinstance(env_from, list):
            for item in env_from:
                if not isinstance(item, Mapping):
                    continue
                _link_ref(
                    pod_id,
                    _field(item, "configMapRef", "config_map_ref"),
                    "ConfigMap",
                    add_node,
                    edges,
                )
                _link_ref(
                    pod_id,
                    _field(item, "secretRef", "secret_ref"),
                    "Secret",
                    add_node,
                    edges,
                )
        env = container.get("env")
        if isinstance(env, list):
            for entry in env:
                if not isinstance(entry, Mapping):
                    continue
                val_from = _field(entry, "valueFrom", "value_from")
                if not isinstance(val_from, Mapping):
                    continue
                _link_ref(
                    pod_id,
                    _field(val_from, "configMapKeyRef", "config_map_key_ref"),
                    "ConfigMap",
                    add_node,
                    edges,
                )
                _link_ref(
                    pod_id,
                    _field(val_from, "secretKeyRef", "secret_key_ref"),
                    "Secret",
                    add_node,
                    edges,
                )

    volumes = spec.get("volumes")
    if isinstance(volumes, list):
        for vol in volumes:
            if not isinstance(vol, Mapping):
                continue
            _link_ref(
                pod_id,
                _field(vol, "configMap", "config_map"),
                "ConfigMap",
                add_node,
                edges,
            )
            secret = vol.get("secret")
            if isinstance(secret, Mapping):
                sname = _field(secret, "secretName", "secret_name")
                if isinstance(sname, str) and sname.strip():
                    sid = add_node("Secret", sname)
                    edges.add((pod_id, sid))
            pvc = _field(
                vol, "persistentVolumeClaim", "persistent_volume_claim"
            )
            if isinstance(pvc, Mapping):
                cname = _field(pvc, "claimName", "claim_name")
                if isinstance(cname, str) and cname.strip():
                    pid = add_node("PersistentVolumeClaim", cname)
                    edges.add((pod_id, pid))

    sa_name = _field(spec, "serviceAccountName", "service_account_name")
    if isinstance(sa_name, str) and sa_name.strip() and sa_name != "default":
        sa_id = add_node("ServiceAccount", sa_name)
        edges.add((pod_id, sa_id))


def _link_ref(
    source_id: str,
    ref: Any,
    kind: str,
    add_node: Any,
    edges: set[tuple[str, str]],
) -> None:
    if isinstance(ref, Mapping):
        name = ref.get("name")
        if isinstance(name, str) and name.strip():
            target_id = add_node(kind, name)
            edges.add((source_id, target_id))


def _extract_ingress_edges(
    ing_id: str,
    spec: Mapping[str, Any],
    add_node: Any,
    edges: set[tuple[str, str]],
) -> None:
    rules = spec.get("rules")
    if not isinstance(rules, list):
        return
    for rule in rules:
        if not isinstance(rule, Mapping):
            continue
        http = rule.get("http")
        if not isinstance(http, Mapping):
            continue
        paths = http.get("paths")
        if not isinstance(paths, list):
            continue
        for path in paths:
            if not isinstance(path, Mapping):
                continue
            backend = path.get("backend")
            if not isinstance(backend, Mapping):
                continue
            svc = backend.get("service")
            svc_name = (
                svc.get("name")
                if isinstance(svc, Mapping)
                else _field(backend, "serviceName", "service_name")
            )
            if isinstance(svc_name, str) and svc_name.strip():
                svc_id = add_node("Service", svc_name)
                edges.add((ing_id, svc_id))
