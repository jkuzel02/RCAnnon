"""Shared application service for REST API and local MCP."""

import asyncio
from collections.abc import Callable, Iterable
from pathlib import Path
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
from rcannon.workflows.openai_client import WorkflowError


class InvalidInputError(ValueError):
    """Raised when caller input fails validation."""


class NamespaceDeniedError(PermissionError):
    """Raised when a namespace is not in the explicit allowlist."""


class ConfigurationError(RuntimeError):
    """Raised when required configuration is missing or invalid."""


class UpstreamError(RuntimeError):
    """Raised when Kubernetes or the model provider fails."""


def _default_k8s_factory(
    rca_kubeconfig_file: Path | None,
) -> tuple[Any, Any, Any]:
    """Load one configured kubeconfig and build read-only clients."""
    if rca_kubeconfig_file is None:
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
    except Exception:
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
            raise InvalidInputError(
                "Workflow must be base, optimal, or mas."
            ) from None
        self._default_workflow = selected
        return selected

    def _require_kubeconfig(self) -> None:
        if (
            self._settings.rca_kubeconfig_file is None
            and self._k8s_factory is _default_k8s_factory
        ):
            raise ConfigurationError("RCA_KUBECONFIG_FILE is not configured.")

    def _authorize_namespace(self, namespace: str) -> None:
        if not is_kubernetes_namespace(namespace):
            raise InvalidInputError("Invalid Kubernetes namespace.")
        if namespace not in self._settings.allowed_namespaces:
            raise NamespaceDeniedError(
                "Namespace is not in the configured allowlist."
            )

    def _get_analysis_service(self) -> Any:
        if self._analysis_service is not None:
            return self._analysis_service
        if not self._settings.openai_api_key:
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
                    close_fn()

        try:
            return await asyncio.to_thread(_collect_once)
        except ValueError:
            raise InvalidInputError("Invalid evidence request.") from None
        except EvidenceReadError:
            raise UpstreamError(
                "Failed to collect Kubernetes evidence."
            ) from None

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
            raise InvalidInputError(
                "Invalid incident or time window."
            ) from None
        analysis_service = self._get_analysis_service()
        snapshot = await self.collect_evidence(namespace)
        try:
            context = IncidentContext(
                incident=incident,
                time_window=time_window,
                **snapshot,
            )
        except ValidationError:
            raise UpstreamError(
                "Collected Kubernetes evidence is invalid."
            ) from None

        try:
            result = await analysis_service.analyze(context, workflow=selected)
        except WorkflowError:
            raise UpstreamError(
                "RCA model analysis failed."
            ) from None
        return selected, result

    @staticmethod
    def _parse_workflow(workflow: Workflow | str) -> Workflow:
        try:
            return Workflow(workflow)
        except ValueError:
            raise InvalidInputError(
                "Workflow must be base, optimal, or mas."
            ) from None

    async def close(self) -> None:
        """Close owned analysis clients."""
        if self._owns_analysis and self._analysis_service is not None:
            await self._analysis_service.close()
            self._analysis_service = None
