"""Shared input and output contracts for RCAnnon workflows."""

from datetime import UTC, datetime
from enum import StrEnum
import re
from typing import Annotated, Literal, Self

from pydantic import (
    AliasChoices,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    StringConstraints,
    field_validator,
    model_validator,
)


_NAMESPACE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
ALL_NAMESPACES = "all"
NonBlankText = Annotated[str, StringConstraints(pattern=r"\S")]
type EvidenceValue = (
    None | bool | int | FiniteFloat | str
    | list[EvidenceValue] | dict[str, EvidenceValue]
)
EvidenceEntry = dict[str, EvidenceValue]


def is_kubernetes_namespace(value: object) -> bool:
    """Check that the value is a Kubernetes namespace name."""
    return isinstance(value, str) and _NAMESPACE.fullmatch(value) is not None


class Workflow(StrEnum):
    QUICK = "quick"
    BALANCED = "balanced"
    DEEP = "deep"


class EvidenceSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    resources: list[EvidenceEntry] = Field(
        default_factory=list,
        validation_alias=AliasChoices("resources", "manifests"),
    )
    events: list[EvidenceEntry] = Field(default_factory=list)
    logs: list[EvidenceEntry] = Field(default_factory=list)
    metrics: list[EvidenceEntry] = Field(default_factory=list)
    checks: list[EvidenceEntry] = Field(default_factory=list)
    flow_logs: list[EvidenceEntry] = Field(default_factory=list)
    resource_limits: list[EvidenceEntry] = Field(default_factory=list)


class TimeWindow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    start: AwareDatetime
    end: AwareDatetime

    @field_validator("start", "end", mode="before")
    @classmethod
    def parse_iso_timestamp(cls, value: object) -> object:
        if isinstance(value, str):
            return datetime.fromisoformat(value)
        return value

    @field_validator("start", "end")
    @classmethod
    def normalize_utc(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def check_bounds(self) -> Self:
        if self.end < self.start:
            raise ValueError("The end must be at or after the start.")
        return self


class IncidentContext(EvidenceSnapshot):
    incident: NonBlankText
    time_window: TimeWindow | None = None


class RCAReport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    cause: NonBlankText
    causal_chain: NonBlankText
    supporting_evidence: list[NonBlankText] = Field(min_length=1)
    remediation: NonBlankText
    recovery_check: NonBlankText


TopologyStatus = Literal["fault", "warning", "healthy"]


class TopologyNode(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: NonBlankText
    kind: NonBlankText
    name: NonBlankText
    status: TopologyStatus


class TopologyEdge(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    source: NonBlankText
    target: NonBlankText
    status: TopologyStatus


class TopologyDiagram(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    nodes: list[TopologyNode] = Field(default_factory=list)
    edges: list[TopologyEdge] = Field(default_factory=list)


EvidenceRowType = Literal[
    "Pod Status",
    "Event",
    "Log",
    "Manifest",
    "Metric",
    "Check",
]


class EvidenceRow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    type: EvidenceRowType
    resource: NonBlankText
    excerpt: NonBlankText
