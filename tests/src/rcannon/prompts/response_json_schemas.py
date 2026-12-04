"""JSON schemas for model responses in prompt tests."""

from rcannon.contracts import RCAReport
from rcannon.workflows.mas_schemas import (
    ConfigurationReport,
    EventsReport,
    NetworkingReport,
    TelemetryReport,
)

RCA_SCHEMA = RCAReport.model_json_schema()
CONFIG_AGENT_RESPONSE_SCHEMA = ConfigurationReport.model_json_schema()
NETWORK_AGENT_RESPONSE_SCHEMA = NetworkingReport.model_json_schema()
EVENTS_AGENT_RESPONSE_SCHEMA = EventsReport.model_json_schema()
TELEMETRY_AGENT_RESPONSE_SCHEMA = TelemetryReport.model_json_schema()
