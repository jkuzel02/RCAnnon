"""Shared application service for REST API and local MCP."""

import asyncio
from collections.abc import Callable, Iterable
from dataclasses import dataclass
import logging
from pathlib import Path
import re
import time
from typing import Any

from kubernetes import client as k8s_client
from kubernetes import config as k8s_config
from pydantic import ValidationError

from rcannon.config import Settings
from rcannon.contracts import (
    ALL_NAMESPACES,
    EvidenceRow,
    IncidentContext,
    RCAReport,
    TimeWindow,
    TopologyDiagram,
    Workflow,
    is_kubernetes_namespace,
)
from rcannon.evidence import (
    EVIDENCE_CRITERIA,
    EvidenceReadError,
    Record,
    collect_evidence,
)
from rcannon.evidence_table import build_evidence_rows
from rcannon.topology import build_topology
from rcannon.workflows import AnalysisService
from rcannon.workflows.openai_client import (
    WorkflowError,
    WorkflowModelSelectionError,
)


logger = logging.getLogger(__name__)

CONNECTIVITY_PROBE_RESPONSE = "\u2713 Works..."
OFF_TOPIC_RESPONSE = (
    "RCAnnon can only help with Kubernetes root cause analysis and cannot "
    "answer unrelated questions. Please describe a Kubernetes or workload "
    "incident in the selected namespace."
)
_PROBE_NORMALIZE_RE = re.compile(r"[^\w\s]+")
_CONNECTIVITY_PROBES = frozenset({
    "test",
    "testing",
    "test test",
    "trying",
    "try",
    "ping",
    "pong",
    "hello",
    "hi",
    "hey",
    "hello test",
    "hi test",
    "just testing",
    "test connection",
    "connection test",
    "connectivity test",
    "smoke test",
    "check",
    "health check",
    "healthcheck",
})
_INCIDENT_DOMAIN_RE = re.compile(
    r"\b("
    r"k8s|kubernetes|cluster|namespace|pod|pods|container|containers|"
    r"deployment|deployments|replicaset|statefulset|daemonset|job|cronjob|"
    r"service|services|ingress|endpoint|endpoints|configmap|secret|pvc|pv|"
    r"volume|volumes|node|nodes|rbac|role|rolebinding|serviceaccount|"
    r"networkpolicy|kube|kubectl|helm|etcd|coredns|dns|cni|kubelet|"
    r"scheduler|apiserver|mesh|istio|envoy|nginx|proxy|gateway|"
    r"loadbalancer|error|errors|fail|fails|failed|failing|failure|crash|"
    r"crashes|crashing|crashed|crashloop|crashloopbackoff|backoff|oom|"
    r"oomkilled|pending|evicted|unhealthy|restart|restarts|restarting|"
    r"terminated|timeout|timed|unreachable|refused|reset|denied|forbidden|"
    r"unauthorized|throttle|throttled|throttling|latency|slow|down|outage|"
    r"degraded|broken|stuck|hung|hang|freeze|spike|leak|full|exhausted|"
    r"pressure|mismatch|missing|invalid|probe|liveness|readiness|startup|"
    r"pull|imagepullbackoff|errimagepull|mount|permission|tls|ssl|cert|"
    r"certificate|port|tcp|udp|http|https|grpc|api|app|application|"
    r"backend|frontend|db|database|redis|postgres|mysql|mongo|kafka|queue|"
    r"worker|server|client|request|requests|response|traffic|network|"
    r"connection|connections|log|logs|metric|metrics|cpu|memory|mem|disk|"
    r"storage|io|incident|issue|alert|alarm|symptom|debug|diagnose|rca|"
    r"root|cause|500|502|503|504|400|401|403|404|429"
    r")\b",
    re.IGNORECASE,
)
_OFF_TOPIC_RE = re.compile(
    r"\b("
    r"weather|forecast|temperature|rain|snow|sunny|climate|"
    r"recipe|recipes|cook|cooking|bake|baking|ingredients|pizza|pasta|"
    r"cake|soup|pancake|pancakes|dinner|breakfast|lunch|"
    r"joke|jokes|funny|riddle|poem|poetry|story|haiku|limerick|song|"
    r"lyrics|capital|population|president|king|queen|history|geography|"
    r"planet|planets|moon|mars|jupiter|translate|translation|horoscope|"
    r"astrology|zodiac|movie|movies|film|actor|actress|football|soccer|"
    r"basketball|tennis|sports|score|stock|stocks|bitcoin|crypto"
    r")\b"
    r"|(?:\b(?:what\s+is\s+the\s+(?:weather|capital|population|time)"
    r"|tell\s+me\s+a\s+(?:joke|story|riddle)"
    r"|write\s+a\s+(?:poem|story|song|haiku)"
    r"|give\s+me\s+a\s+recipe"
    r"|who\s+(?:won|is\s+the\s+president)"
    r"|meaning\s+of\s+life)\b)",
    re.IGNORECASE,
)


def is_connectivity_probe(incident: str) -> bool:
    """Return True when incident is a simple connectivity test probe."""
    normalized = " ".join(
        _PROBE_NORMALIZE_RE.sub(" ", incident.lower()).split()
    )
    return normalized in _CONNECTIVITY_PROBES


def is_off_topic_incident(incident: str) -> bool:
    """Return True for obvious non-Kubernetes off-topic queries."""
    if _INCIDENT_DOMAIN_RE.search(incident):
        return False
    return _OFF_TOPIC_RE.search(incident) is not None


def _duration_ms(started: float) -> float:
    return max(0.0, round((time.perf_counter() - started) * 1000.0, 1))


class InvalidInputError(ValueError):
    """Raised when caller input fails validation."""


class NamespaceDeniedError(PermissionError):
    """Raised when a namespace is not in the explicit allowlist."""


class ConfigurationError(RuntimeError):
    """Raised when required configuration is missing or invalid."""


class UpstreamError(RuntimeError):
    """Raised when Kubernetes or the model provider fails."""

    code: str | None = None


class ModelSelectionError(UpstreamError):
    """Raised when the provider rejects the configured model ID."""

    code = "invalid_model"


@dataclass(frozen=True)
class AnalysisOutcome:
    """Detailed RCA result with optional zero-token enrichments."""

    workflow: Workflow
    report: str | RCAReport
    topology: TopologyDiagram | None = None
    evidence_rows: list[EvidenceRow] | None = None


def _default_k8s_factory(
    rca_kubeconfig_file: Path | None,
) -> tuple[Any, Any, Any]:
    """Load one configured kubeconfig and build read-only clients."""
    if rca_kubeconfig_file is None:
        logger.error(
            "Kubernetes client setup failed reason=kubeconfig_not_configured"
        )
        raise ConfigurationError("RCA_KUBECONFIG_FILE is not configured.")
    try:
        configuration = k8s_client.Configuration()
        k8s_config.load_kube_config(
            config_file=str(rca_kubeconfig_file),
            client_configuration=configuration,
            persist_config=False,
        )
        api_client = k8s_client.ApiClient(configuration=configuration)
        return (
            k8s_client.CoreV1Api(api_client),
            k8s_client.CustomObjectsApi(api_client),
            api_client,
        )
    except Exception as exc:
        logger.error(
            "Kubernetes client setup failed reason=kubeconfig_load_failed "
            "error_type=%s",
            type(exc).__name__,
        )
        raise ConfigurationError(
            "Failed to load the configured kubeconfig."
        ) from None


class RCAnnonService:
    """Shared namespace-guarded service for evidence and RCA."""

    def __init__(
        self,
        settings: Settings,
        *,
        analysis_service: Any | None = None,
        collector: Callable[..., dict[str, list[Record]]] | None = None,
        k8s_client_factory: Callable[
            [Path | None], tuple[Any, Any, Any]
        ] | None = None,
    ) -> None:
        self._settings = settings
        self._default_workflow = settings.default_workflow
        self._analysis_service = analysis_service
        self._owns_analysis = analysis_service is None
        self._collector = collect_evidence if collector is None else collector
        self._k8s_factory = (
            _default_k8s_factory
            if k8s_client_factory is None
            else k8s_client_factory
        )

    def list_workflows(self) -> list[str]:
        """Return all supported RCA workflow names."""
        return [workflow.value for workflow in Workflow]

    def get_default_workflow(self) -> Workflow:
        """Return the current process-local default workflow."""
        return self._default_workflow

    def set_default_workflow(self, workflow: Workflow | str) -> Workflow:
        """Update the process-local default workflow."""
        try:
            selected = Workflow(workflow)
        except ValueError:
            logger.warning("Default workflow update rejected")
            raise InvalidInputError(
                "Workflow must be quick, balanced, or deep."
            ) from None
        self._default_workflow = selected
        return selected

    def is_kubeconfig_missing(self) -> bool:
        """Check whether the default Kubernetes factory lacks config."""
        return (
            self._settings.rca_kubeconfig_file is None
            and self._k8s_factory is _default_k8s_factory
        )

    def _require_kubeconfig(self) -> None:
        if self.is_kubeconfig_missing():
            logger.error(
                "Configuration check failed reason=kubeconfig_not_configured"
            )
            raise ConfigurationError("RCA_KUBECONFIG_FILE is not configured.")

    def _authorize_namespace(self, namespace: str) -> None:
        if namespace == ALL_NAMESPACES:
            return
        if not is_kubernetes_namespace(namespace):
            logger.warning("Namespace validation failed")
            raise InvalidInputError("Invalid Kubernetes namespace.")
        if (
            self._settings.allowed_namespaces
            and namespace not in self._settings.allowed_namespaces
        ):
            logger.warning("Namespace access denied")
            raise NamespaceDeniedError(
                "Namespace is not in the configured allowlist."
            )

    def _discover_namespaces_with_api(self, core_api: Any) -> list[str]:
        list_ns = getattr(core_api, "list_namespace", None)
        if not callable(list_ns):
            return list(self._settings.allowed_namespaces)
        response = list_ns(_request_timeout=(3, 10))
        items = (
            response.get("items")
            if isinstance(response, dict)
            else getattr(response, "items", None)
        )
        names: list[str] = []
        for item in items or []:
            if isinstance(item, dict):
                name = (item.get("metadata") or {}).get("name")
            else:
                meta = getattr(item, "metadata", None)
                name = getattr(meta, "name", None)
            if isinstance(name, str) and is_kubernetes_namespace(name):
                names.append(name)
        discovered = sorted(set(names))
        if self._settings.allowed_namespaces:
            allowed = set(self._settings.allowed_namespaces)
            return [ns for ns in discovered if ns in allowed]
        return discovered

    async def list_namespaces(self) -> list[str]:
        """List discovered namespaces, filtered by allowlist if set."""
        fallback = list(self._settings.allowed_namespaces)
        if self.is_kubeconfig_missing():
            return fallback

        def _list_once() -> list[str]:
            core_api, _custom_api, api_client = self._k8s_factory(
                self._settings.rca_kubeconfig_file
            )
            try:
                return self._discover_namespaces_with_api(core_api)
            finally:
                close_fn = getattr(api_client, "close", None)
                if callable(close_fn):
                    try:
                        close_fn()
                    except Exception:
                        pass

        try:
            return await asyncio.to_thread(_list_once)
        except Exception as exc:
            logger.warning(
                "Namespace discovery failed error_type=%s; using fallback",
                type(exc).__name__,
            )
            return fallback

    def _get_analysis_service(self) -> Any:
        if self._analysis_service is not None:
            return self._analysis_service
        if not self._settings.openai_api_key:
            logger.error(
                "Configuration check failed "
                "reason=openai_api_key_not_configured"
            )
            raise ConfigurationError("OPENAI_API_KEY is not configured.")
        self._analysis_service = AnalysisService(self._settings)
        return self._analysis_service

    async def collect_evidence(
        self,
        namespace: str = ALL_NAMESPACES,
        criteria: Iterable[str] | None = None,
    ) -> dict[str, list[Record]]:
        """Collect redacted evidence for one or all namespaces."""
        self._require_kubeconfig()
        self._authorize_namespace(namespace)
        selected_criteria = (
            EVIDENCE_CRITERIA
            if criteria is None
            else tuple(dict.fromkeys(criteria))
        )
        if any(c not in EVIDENCE_CRITERIA for c in selected_criteria):
            logger.warning(
                "Evidence collection rejected namespace=%s "
                "reason=invalid_criteria",
                namespace,
            )
            raise InvalidInputError("Invalid evidence request.")

        def _collect_once() -> dict[str, list[Record]]:
            core_api, custom_api, api_client = self._k8s_factory(
                self._settings.rca_kubeconfig_file
            )
            try:
                if namespace != ALL_NAMESPACES:
                    return self._collector(
                        namespace=namespace,
                        criteria=selected_criteria,
                        core_api=core_api,
                        custom_api=custom_api,
                    )

                if self._settings.allowed_namespaces:
                    target_namespaces = list(self._settings.allowed_namespaces)
                else:
                    try:
                        target_namespaces = (
                            self._discover_namespaces_with_api(core_api)
                        )
                    except Exception as err:
                        status = getattr(err, "status", None)
                        detail = (
                            f"HTTP {status}"
                            if type(status) is int
                            else "request failed"
                        )
                        raise EvidenceReadError(
                            f"Kubernetes namespaces: {detail}"
                        ) from None

                merged: dict[str, list[Record]] = {
                    criterion: [] for criterion in selected_criteria
                }
                if not target_namespaces:
                    return merged

                last_forbidden: EvidenceReadError | None = None
                succeeded = 0
                for target_ns in target_namespaces:
                    try:
                        part = self._collector(
                            namespace=target_ns,
                            criteria=selected_criteria,
                            core_api=core_api,
                            custom_api=custom_api,
                        )
                    except EvidenceReadError as err:
                        if "HTTP 403" in str(err):
                            last_forbidden = err
                            logger.warning(
                                "Skipping forbidden namespace=%s during "
                                "all-namespaces collection",
                                target_ns,
                            )
                            continue
                        raise
                    succeeded += 1
                    for criterion in selected_criteria:
                        items = part.get(criterion)
                        if isinstance(items, list):
                            merged[criterion].extend(items)

                if succeeded == 0 and last_forbidden is not None:
                    raise last_forbidden
                return merged
            finally:
                close_fn = getattr(api_client, "close", None)
                if callable(close_fn):
                    try:
                        close_fn()
                    except Exception as exc:
                        logger.warning(
                            "Kubernetes client close failed error_type=%s",
                            type(exc).__name__,
                        )

        logger.info(
            "Evidence collection started namespace=%s criteria=%d",
            namespace,
            len(selected_criteria),
        )
        started = time.perf_counter()
        try:
            snapshot = await asyncio.to_thread(_collect_once)
        except ConfigurationError:
            raise
        except ValueError:
            logger.warning(
                "Evidence collection failed namespace=%s "
                "reason=invalid_request duration_ms=%.1f",
                namespace,
                _duration_ms(started),
            )
            raise InvalidInputError("Invalid evidence request.") from None
        except EvidenceReadError:
            logger.error(
                "Evidence collection failed namespace=%s "
                "reason=upstream_read_error duration_ms=%.1f",
                namespace,
                _duration_ms(started),
            )
            raise UpstreamError(
                "Failed to collect Kubernetes evidence."
            ) from None
        except Exception as exc:
            logger.error(
                "Evidence collection failed namespace=%s "
                "reason=unexpected_error error_type=%s duration_ms=%.1f",
                namespace,
                type(exc).__name__,
                _duration_ms(started),
            )
            raise
        record_count = (
            sum(
                len(items)
                for items in snapshot.values()
                if isinstance(items, list)
            )
            if isinstance(snapshot, dict)
            else 0
        )
        logger.info(
            "Evidence collection completed namespace=%s criteria=%d "
            "records=%d duration_ms=%.1f",
            namespace,
            len(selected_criteria),
            record_count,
            _duration_ms(started),
        )
        return snapshot

    async def analyze(
        self,
        *,
        namespace: str = ALL_NAMESPACES,
        incident: str,
        workflow: Workflow | str | None = None,
        time_window: TimeWindow | dict[str, Any] | None = None,
    ) -> tuple[Workflow, str | RCAReport]:
        """Collect evidence and run the selected RCA workflow."""
        outcome = await self.analyze_detailed(
            namespace=namespace,
            incident=incident,
            workflow=workflow,
            time_window=time_window,
        )
        return outcome.workflow, outcome.report

    async def analyze_detailed(
        self,
        *,
        namespace: str = ALL_NAMESPACES,
        incident: str,
        workflow: Workflow | str | None = None,
        time_window: TimeWindow | dict[str, Any] | None = None,
    ) -> AnalysisOutcome:
        """Collect evidence, run RCA, and attach zero-token metadata."""
        self._require_kubeconfig()
        self._authorize_namespace(namespace)
        selected = (
            self._default_workflow
            if workflow is None
            else self._parse_workflow(workflow)
        )
        try:
            IncidentContext(incident=incident, time_window=time_window)
        except ValidationError:
            logger.warning(
                "RCA analysis rejected namespace=%s workflow=%s "
                "reason=invalid_input",
                namespace,
                selected.value,
            )
            raise InvalidInputError(
                "Invalid incident or time window."
            ) from None
        if is_connectivity_probe(incident):
            logger.info(
                "RCA analysis short-circuited namespace=%s workflow=%s "
                "reason=connectivity_probe",
                namespace,
                selected.value,
            )
            return AnalysisOutcome(
                workflow=selected, report=CONNECTIVITY_PROBE_RESPONSE
            )
        if is_off_topic_incident(incident):
            logger.info(
                "RCA analysis short-circuited namespace=%s workflow=%s "
                "reason=off_topic",
                namespace,
                selected.value,
            )
            return AnalysisOutcome(
                workflow=selected, report=OFF_TOPIC_RESPONSE
            )
        analysis_service = self._get_analysis_service()
        snapshot = await self.collect_evidence(namespace)
        try:
            context = IncidentContext(
                incident=incident,
                time_window=time_window,
                **snapshot,
            )
        except ValidationError:
            logger.error(
                "RCA analysis failed namespace=%s workflow=%s "
                "reason=invalid_evidence",
                namespace,
                selected.value,
            )
            raise UpstreamError(
                "Collected Kubernetes evidence is invalid."
            ) from None

        started = time.perf_counter()
        try:
            result = await analysis_service.analyze(context, workflow=selected)
        except WorkflowModelSelectionError:
            logger.error(
                "RCA analysis failed namespace=%s workflow=%s "
                "reason=invalid_model duration_ms=%.1f",
                namespace,
                selected.value,
                _duration_ms(started),
            )
            raise ModelSelectionError(
                "The configured OPENAI_MODEL was rejected by the model "
                "provider. Verify OPENAI_MODEL against the provider's "
                "available model IDs; if running with Docker Compose, "
                "rerun the same docker compose up -d command with the "
                "same -f files used to launch it."
            ) from None
        except WorkflowError:
            logger.error(
                "RCA analysis failed namespace=%s workflow=%s "
                "reason=workflow_error duration_ms=%.1f",
                namespace,
                selected.value,
                _duration_ms(started),
            )
            raise UpstreamError(
                "RCA model analysis failed."
            ) from None
        except Exception as exc:
            logger.error(
                "RCA analysis failed namespace=%s workflow=%s "
                "reason=unexpected_error error_type=%s duration_ms=%.1f",
                namespace,
                selected.value,
                type(exc).__name__,
                _duration_ms(started),
            )
            raise

        topology: TopologyDiagram | None = None
        evidence_rows: list[EvidenceRow] | None = None
        if selected != Workflow.QUICK and isinstance(result, RCAReport):
            topology = build_topology(context, result)
            evidence_rows = build_evidence_rows(context, result)

        return AnalysisOutcome(
            workflow=selected,
            report=result,
            topology=topology,
            evidence_rows=evidence_rows,
        )

    @staticmethod
    def _parse_workflow(workflow: Workflow | str) -> Workflow:
        try:
            return Workflow(workflow)
        except ValueError:
            logger.warning("Invalid workflow requested")
            raise InvalidInputError(
                "Workflow must be quick, balanced, or deep."
            ) from None

    async def close(self) -> None:
        """Close owned analysis clients."""
        if self._owns_analysis and self._analysis_service is not None:
            analysis_service = self._analysis_service
            self._analysis_service = None
            await analysis_service.close()
