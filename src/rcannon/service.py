"""Shared application service for REST API and local MCP."""

import asyncio
from collections.abc import Callable, Iterable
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
    IncidentContext,
    RCAReport,
    TimeWindow,
    Workflow,
    is_kubernetes_namespace,
)
from rcannon.evidence import (
    EVIDENCE_CRITERIA,
    EvidenceReadError,
    Record,
    collect_evidence,
)
from rcannon.workflows import AnalysisService
from rcannon.workflows.openai_client import (
    WorkflowError,
    WorkflowModelSelectionError,
)


logger = logging.getLogger(__name__)

CONNECTIVITY_PROBE_RESPONSE = "\u2713 Works..."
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


def is_connectivity_probe(incident: str) -> bool:
    """Return True when incident is a simple connectivity test probe."""
    normalized = " ".join(
        _PROBE_NORMALIZE_RE.sub(" ", incident.lower()).split()
    )
    return normalized in _CONNECTIVITY_PROBES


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
                "Workflow must be base, optimal, or mas."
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
        if not is_kubernetes_namespace(namespace):
            logger.warning("Namespace validation failed")
            raise InvalidInputError("Invalid Kubernetes namespace.")
        if namespace not in self._settings.allowed_namespaces:
            logger.warning("Namespace access denied")
            raise NamespaceDeniedError(
                "Namespace is not in the configured allowlist."
            )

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
        namespace: str,
        criteria: Iterable[str] | None = None,
    ) -> dict[str, list[Record]]:
        """Collect redacted evidence for an allowlisted namespace."""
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
                return self._collector(
                    namespace=namespace,
                    criteria=selected_criteria,
                    core_api=core_api,
                    custom_api=custom_api,
                )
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
        namespace: str,
        incident: str,
        workflow: Workflow | str | None = None,
        time_window: TimeWindow | dict[str, Any] | None = None,
    ) -> tuple[Workflow, str | RCAReport]:
        """Collect evidence and run the selected RCA workflow."""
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
            return selected, CONNECTIVITY_PROBE_RESPONSE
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
        return selected, result

    @staticmethod
    def _parse_workflow(workflow: Workflow | str) -> Workflow:
        try:
            return Workflow(workflow)
        except ValueError:
            logger.warning("Invalid workflow requested")
            raise InvalidInputError(
                "Workflow must be base, optimal, or mas."
            ) from None

    async def close(self) -> None:
        """Close owned analysis clients."""
        if self._owns_analysis and self._analysis_service is not None:
            analysis_service = self._analysis_service
            self._analysis_service = None
            await analysis_service.close()
