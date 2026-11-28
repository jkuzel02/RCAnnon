"""Canonical JSON schemas and prompt allowlist for RCAnnon."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

# Require at least one non-whitespace character so blank strings fail.
TEXT = {"type": "string", "pattern": r"\S"}


def array(items: dict, *, minimum: int = 0) -> dict:
    """Build a JSON Schema array definition with a minimum item count."""
    # Centralize array schema construction so minItems is explicit.
    return {"type": "array", "items": items, "minItems": minimum}


def object_with(**fields: dict) -> dict:
    """Build a strict JSON Schema object requiring all declared fields."""
    # Closed schema: every declared field is required, extras rejected.
    return {
        "type": "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    }


# Canonical root-cause output schema; requires >= 1 evidence item.
RCA = object_with(
    cause=TEXT,
    causal_chain=TEXT,
    supporting_evidence=array(TEXT, minimum=1),
    remediation=TEXT,
    recovery_check=TEXT,
)

# Benchmark and runtime case envelope pairing context with ground truth.
CASE = object_with(
    context=object_with(
        incident=TEXT,
        # Allow null, string, or structured range for time_window.
        time_window={"type": ["null", "string", "object"]},
        # Resources must be objects; other buckets stay open.
        resources=array({"type": "object"}),
        events=array({}),
        logs=array({}),
        metrics=array({}),
        checks=array({}),
    ),
    # Unpack hyphenated key because Python kwargs cannot contain "-".
    **{"root-cause": RCA},
)

# Specialist MAS report schemas keyed by agent name, each pinned with
# a const "agent" discriminator for strict routing and validation.
REPORT_SCHEMAS = {
    "k8s-config-events": object_with(
        agent={"const": "k8s-config-events"},
        anomalies=array(
            object_with(
                resource=TEXT,
                field=TEXT,
                issue=TEXT,
                severity={"enum": ["low", "medium", "high"]},
            )
        ),
        suspicious_resources=array(TEXT),
        significant_events=array(
            object_with(reason=TEXT, involved_object=TEXT, message=TEXT)
        ),
        preliminary_assessment=TEXT,
    ),
    "logs-connectivity": object_with(
        agent={"const": "logs-connectivity"},
        log_findings=array(
            object_with(
                source=TEXT,
                level={"enum": ["info", "warning", "error"]},
                summary=TEXT,
            )
        ),
        connectivity_findings=array(
            object_with(
                target=TEXT, status={"enum": ["passed", "failed"]}, details=TEXT
            )
        ),
        runtime_failure_mode=TEXT,
        preliminary_assessment=TEXT,
    ),
    "metrics-telemetry": object_with(
        agent={"const": "metrics-telemetry"},
        resource_findings=array(
            object_with(
                metric_name=TEXT,
                observed_value=TEXT,
                # Limit may be absent (null) when no quota/limit is set.
                limit_value={"anyOf": [TEXT, {"type": "null"}]},
                # Include "uncollected" so missing metrics are explicit.
                status={
                    "enum": [
                        "normal",
                        "elevated",
                        "saturated",
                        "throttled",
                        "uncollected",
                    ]
                },
                analysis=TEXT,
            )
        ),
        throttling_detected={"type": "boolean"},
        saturation_identified={"anyOf": [TEXT, {"type": "null"}]},
        preliminary_assessment=TEXT,
    ),
}

# Fixed allowlist of relative prompt paths under prompts/ to prevent
# arbitrary file reads or path traversal.
PROMPT_ALLOWLIST: frozenset[str] = frozenset(
    {
        "base.md",
        "optimal.md",
        "mas/k8s-config-events.md",
        "mas/logs-connectivity.md",
        "mas/metrics-telemetry.md",
        "mas/coordinator.md",
    }
)

# Maps IncidentContext source keys to specialist report list fields
# for cross-source hallucination checks.
OBSERVATION_FIELDS: dict[str, str] = {
    "events": "significant_events",
    "logs": "log_findings",
    "checks": "connectivity_findings",
}


def validate_observations(
    report: Mapping[str, Any], payload: Mapping[str, Any]
) -> None:
    """Reject affirmative specialist findings when the input source is empty."""
    # Reject non-empty findings when the matching input source is empty.
    for source, findings in OBSERVATION_FIELDS.items():
        if findings in report and not payload.get(source) and report[findings]:
            raise ValueError(f"Reported {findings} with no {source} in the input.")
    if "metrics" in payload and not payload["metrics"]:
        # When metrics are absent, only "uncollected" is valid;
        # throttling, saturation, or measured states mean hallucination.
        if (
            report.get("throttling_detected")
            or report.get("saturation_identified") is not None
            or any(
                finding.get("status") != "uncollected"
                for finding in report.get("resource_findings", [])
            )
        ):
            raise ValueError("Reported measured behavior with no metrics in the input.")


def parse_and_validate_json(
    raw: str,
    schema: dict[str, Any],
    *,
    label: str = "response",
) -> dict[str, Any]:
    """Strictly parse a JSON object string and validate it against a JSON Schema."""
    # Guard against non-string inputs before calling json.loads.
    if not isinstance(raw, str):
        raise ValueError(f"Invalid {label}: expected a JSON string.")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as error:
        # Suppress raw traceback; report only line and column.
        raise ValueError(
            f"Invalid {label} JSON (line {error.lineno}, column {error.colno})."
        ) from None
    try:
        # Validate against Draft 2020-12 to match canonical schemas.
        Draft202012Validator(schema).validate(parsed)
    except ValidationError as error:
        # Format dotted path and failing keyword without payload dump.
        location = ".".join(map(str, error.absolute_path)) or "root"
        raise ValueError(
            f"Invalid {label} schema at {location} ({error.validator})."
        ) from None
    return parsed
