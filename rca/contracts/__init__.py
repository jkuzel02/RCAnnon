"""Shared contracts and schemas for RCAnnon."""

# Re-export provider types and credential-safe exception hierarchy.
from .provider import (
    CompleteFn,
    PromptNotAllowedError,
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderResponse,
    ProviderResponseError,
    ProviderTimeoutError,
)

# Re-export runtime evidence snapshot, usage, and run result models.
from .runtime import (
    CANONICAL_EVIDENCE_SOURCES,
    DEGRADED_COVERAGE_STATUSES,
    CollectorFn,
    CoverageStatus,
    EvidenceSnapshot,
    RunResult,
    RunStatus,
    RunUsage,
    SnapshotSourceType,
    SourceCoverage,
    TargetSelector,
    VariantName,
    compute_scope_hash,
    derive_default_coverage,
    utc_now_iso,
)

# Re-export canonical JSON schemas, prompt allowlist, and validators.
from .schemas import (
    CASE,
    OBSERVATION_FIELDS,
    PROMPT_ALLOWLIST,
    RCA,
    REPORT_SCHEMAS,
    TEXT,
    array,
    object_with,
    validate_observations,
)

# Public contract surface exposed at the package root.
__all__ = [
    "CANONICAL_EVIDENCE_SOURCES",
    "CASE",
    "CollectorFn",
    "CompleteFn",
    "CoverageStatus",
    "DEGRADED_COVERAGE_STATUSES",
    "EvidenceSnapshot",
    "OBSERVATION_FIELDS",
    "PROMPT_ALLOWLIST",
    "PromptNotAllowedError",
    "ProviderAuthError",
    "ProviderError",
    "ProviderRateLimitError",
    "ProviderResponse",
    "ProviderResponseError",
    "ProviderTimeoutError",
    "RCA",
    "REPORT_SCHEMAS",
    "RunResult",
    "RunStatus",
    "RunUsage",
    "SnapshotSourceType",
    "SourceCoverage",
    "TEXT",
    "TargetSelector",
    "VariantName",
    "array",
    "compute_scope_hash",
    "derive_default_coverage",
    "object_with",
    "utc_now_iso",
    "validate_observations",
]
