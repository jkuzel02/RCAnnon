"""JSON schemas for model responses in prompt tests."""

TEXT = {
    "type": "string",
    "pattern": r"\S",
}

TEXT_ARRAY = {
    "type": "array",
    "items": TEXT,
    "minItems": 1,
}

RCA_FIELDS = {
    "cause": TEXT,
    "causal_chain": TEXT,
    "supporting_evidence": TEXT_ARRAY,
    "remediation": TEXT,
    "recovery_check": TEXT,
}

RCA_SCHEMA = {
    "type": "object",
    "properties": RCA_FIELDS,
    "required": list(RCA_FIELDS),
    "additionalProperties": False,
}

ANOMALY_FIELDS = {
    "resource": TEXT,
    "field": TEXT,
    "issue": TEXT,
    "severity": {
        "enum": [
            "low",
            "medium",
            "high",
            "critical"
        ]
    },
}

CONFIG_AGENT_RESPONSE_FIELDS = {
    "agent": {
        "const": "configuration"
    },
    "anomalies": {
        "type": "array",
        "items": {
            "type": "object",
            "properties": ANOMALY_FIELDS,
            "required": list(ANOMALY_FIELDS),
            "additionalProperties": False,
        },
    },
    "suspicious_resources": {
        "type": "array",
        "items": TEXT
    },
    "preliminary_assessment": TEXT,
}

CONFIG_AGENT_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": CONFIG_AGENT_RESPONSE_FIELDS,
    "required": list(CONFIG_AGENT_RESPONSE_FIELDS),
    "additionalProperties": False,
}

NETWORK_FINDING_FIELDS = {
    "target": TEXT,
    "protocol": TEXT,
    "status": {"enum": ["passed", "failed", "unknown"]},
    "details": TEXT,
    "evidence": {"type": "array", "items": TEXT, "minItems": 1},
}

NETWORK_AGENT_RESPONSE_FIELDS = {
    "agent": {"const": "networking"},
    "network_findings": {
        "type": "array",
        "items": {
            "type": "object",
            "properties": NETWORK_FINDING_FIELDS,
            "required": list(NETWORK_FINDING_FIELDS),
            "additionalProperties": False,
        },
    },
    "preliminary_assessment": TEXT,
}

NETWORK_AGENT_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": NETWORK_AGENT_RESPONSE_FIELDS,
    "required": list(NETWORK_AGENT_RESPONSE_FIELDS),
    "additionalProperties": False,
}

LOG_FINDING_FIELDS = {
    "source": TEXT,
    "level": {"enum": ["info", "warning", "error"]},
    "summary": TEXT,
}

SIGNIFICANT_EVENT_FIELDS = {
    "reason": TEXT,
    "involved_object": TEXT,
    "message": TEXT,
}

EVENTS_AGENT_RESPONSE_FIELDS = {
    "agent": {"const": "events"},
    "log_findings": {
        "type": "array",
        "items": {
            "type": "object",
            "properties": LOG_FINDING_FIELDS,
            "required": list(LOG_FINDING_FIELDS),
            "additionalProperties": False,
        },
    },
    "significant_events": {
        "type": "array",
        "items": {
            "type": "object",
            "properties": SIGNIFICANT_EVENT_FIELDS,
            "required": list(SIGNIFICANT_EVENT_FIELDS),
            "additionalProperties": False,
        },
    },
    "runtime_failure_mode": TEXT,
    "preliminary_assessment": TEXT,
}

EVENTS_AGENT_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": EVENTS_AGENT_RESPONSE_FIELDS,
    "required": list(EVENTS_AGENT_RESPONSE_FIELDS),
    "additionalProperties": False,
}

RESOURCE_FINDING_FIELDS = {
    "metric_name": TEXT,
    "observed_value": TEXT,
    "limit_value": {"anyOf": [TEXT, {"type": "null"}]},
    "status": {
        "enum": ["normal", "elevated", "throttled", "saturated", "uncollected"]
    },
    "analysis": TEXT,
}

TELEMETRY_AGENT_RESPONSE_FIELDS = {
    "agent": {"const": "telemetry"},
    "resource_findings": {
        "type": "array",
        "items": {
            "type": "object",
            "properties": RESOURCE_FINDING_FIELDS,
            "required": list(RESOURCE_FINDING_FIELDS),
            "additionalProperties": False,
        },
    },
    "throttling_detected": {"type": "boolean"},
    "saturation_identified": {"anyOf": [TEXT, {"type": "null"}]},
    "preliminary_assessment": TEXT,
}

TELEMETRY_AGENT_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": TELEMETRY_AGENT_RESPONSE_FIELDS,
    "required": list(TELEMETRY_AGENT_RESPONSE_FIELDS),
    "additionalProperties": False,
}
