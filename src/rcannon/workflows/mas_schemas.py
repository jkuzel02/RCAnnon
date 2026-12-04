"""Strict Pydantic schemas for MAS specialist agent outputs."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from rcannon.contracts import NonBlankText


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ConfigAnomaly(_StrictModel):
    resource: NonBlankText
    field: NonBlankText
    issue: NonBlankText
    severity: Literal["low", "medium", "high", "critical"]


class ConfigurationReport(_StrictModel):
    agent: Literal["configuration"]
    anomalies: list[ConfigAnomaly]
    suspicious_resources: list[NonBlankText]
    preliminary_assessment: NonBlankText


class NetworkFinding(_StrictModel):
    target: NonBlankText
    protocol: NonBlankText
    status: Literal["passed", "failed", "unknown"]
    details: NonBlankText
    evidence: list[NonBlankText] = Field(min_length=1)


class NetworkingReport(_StrictModel):
    agent: Literal["networking"]
    network_findings: list[NetworkFinding]
    preliminary_assessment: NonBlankText


class LogFinding(_StrictModel):
    source: NonBlankText
    level: Literal["info", "warning", "error"]
    summary: NonBlankText


class SignificantEvent(_StrictModel):
    reason: NonBlankText
    involved_object: NonBlankText
    message: NonBlankText


class EventsReport(_StrictModel):
    agent: Literal["events"]
    log_findings: list[LogFinding]
    significant_events: list[SignificantEvent]
    runtime_failure_mode: NonBlankText
    preliminary_assessment: NonBlankText


class ResourceFinding(_StrictModel):
    metric_name: NonBlankText
    observed_value: NonBlankText
    limit_value: NonBlankText | None
    status: Literal[
        "normal", "elevated", "throttled", "saturated", "uncollected"
    ]
    analysis: NonBlankText


class TelemetryReport(_StrictModel):
    agent: Literal["telemetry"]
    resource_findings: list[ResourceFinding]
    throttling_detected: StrictBool
    saturation_identified: NonBlankText | None
    preliminary_assessment: NonBlankText
