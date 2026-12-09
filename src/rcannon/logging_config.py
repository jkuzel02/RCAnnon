"""UTC ISO 8601 logging formatters for RCAnnon and Uvicorn."""

import logging
import time

from opentelemetry import trace
from uvicorn.logging import AccessFormatter, DefaultFormatter


RCANNON_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


class _UTCFormatterMixin:
    """Format log timestamps in UTC ISO 8601 with a trailing Z."""

    def format(self, record):
        message = super().format(record)
        ids = trace.get_current_span().get_span_context()
        if ids.is_valid:
            return (
                f"{message} trace_id={ids.trace_id:032x} "
                f"span_id={ids.span_id:016x}"
            )
        return message

    converter = staticmethod(time.gmtime)
    default_time_format = "%Y-%m-%dT%H:%M:%S"
    default_msec_format = "%s.%03dZ"


class UTCFormatter(_UTCFormatterMixin, logging.Formatter):
    """Standard logging formatter with UTC ISO 8601 timestamps."""


class UTCDefaultFormatter(_UTCFormatterMixin, DefaultFormatter):
    """Uvicorn runtime formatter with UTC ISO 8601 timestamps."""


class UTCAccessFormatter(_UTCFormatterMixin, AccessFormatter):
    """Uvicorn access formatter with UTC ISO 8601 timestamps."""
