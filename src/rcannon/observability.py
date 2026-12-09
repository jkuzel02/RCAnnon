"""Optional OpenTelemetry with safe signals and background export."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
import logging
import os
import re
import time
from uuid import uuid4
from urllib.parse import urlsplit

from opentelemetry import trace
from opentelemetry._logs import SeverityNumber
from opentelemetry.exporter.otlp.proto.http._log_exporter import (
    OTLPLogExporter,
)
from opentelemetry.exporter.otlp.proto.http.metric_exporter import (
    OTLPMetricExporter,
)
from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
    OTLPSpanExporter,
)
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.metrics.view import (
    ExplicitBucketHistogramAggregation,
    View,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
)
from opentelemetry.trace import SpanKind, StatusCode


logger = logging.getLogger(__name__)
_SCOPE = ContextVar("rcannon_telemetry", default=None)
_AGENT = ContextVar("rcannon_telemetry_agent", default=None)
_BUCKETS = (0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60, 120, 300)


@dataclass
class RequestSignals:
    telemetry: "Telemetry"
    entrypoint: str
    workflow: str = "unknown"
    failed: bool = False
    analyzes_incident: bool = False


class Telemetry:
    """Own telemetry providers for one application lifetime."""

    def __init__(
        self, *, span_exporter=None, metric_reader=None, log_exporter=None,
        batch=False, service_name="rcannon",
    ):
        resource = Resource({
            "service.name": service_name,
            "service.instance.id": str(uuid4()),
        })
        self.traces = TracerProvider(
            resource=resource, shutdown_on_exit=False,
        )
        self.metrics = MeterProvider(
            resource=resource,
            metric_readers=[metric_reader] if metric_reader else [],
            shutdown_on_exit=False,
            views=[
                View(
                    instrument_name=name,
                    aggregation=ExplicitBucketHistogramAggregation(_BUCKETS),
                )
                for name in (
                    "rcannon.rca.duration",
                    "rcannon.evidence.collection.duration",
                    "gen_ai.client.operation.duration",
                )
            ],
        )
        self.logs = LoggerProvider(
            resource=resource, shutdown_on_exit=False,
        )
        if span_exporter is not None:
            processor = BatchSpanProcessor if batch else SimpleSpanProcessor
            self.traces.add_span_processor(processor(span_exporter))
        if log_exporter is not None:
            self.logs.add_log_record_processor(
                BatchLogRecordProcessor(log_exporter, max_queue_size=512),
            )
        self.tracer = self.traces.get_tracer("rcannon")
        self.log = self.logs.get_logger("rcannon")
        meter = self.metrics.get_meter("rcannon")
        self.requests = meter.create_counter("rcannon.rca.requests")
        self.duration = meter.create_histogram(
            "rcannon.rca.duration", unit="s",
        )
        self.evidence = meter.create_histogram(
            "rcannon.evidence.collection.duration", unit="s",
        )
        self.model = meter.create_histogram(
            "gen_ai.client.operation.duration", unit="s",
        )
        self.tokens = meter.create_counter("gen_ai.client.token.usage")
        self.schema = meter.create_counter("rcannon.rca.schema_valid")

    @classmethod
    def from_env(cls, *, service_name="rcannon"):
        endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
        if not endpoint:
            return None
        try:
            url = urlsplit(endpoint)
            if (
                url.scheme not in ("http", "https") or not url.hostname
                or url.username is not None or url.query or url.fragment
            ):
                logger.warning("Invalid OpenTelemetry HTTP endpoint")
                return None
            base_url = endpoint.rstrip("/")
            return cls(
                span_exporter=OTLPSpanExporter(
                    endpoint=f"{base_url}/v1/traces", timeout=2,
                ),
                metric_reader=PeriodicExportingMetricReader(
                    OTLPMetricExporter(
                        endpoint=f"{base_url}/v1/metrics", timeout=2,
                    ),
                    export_interval_millis=10_000,
                    export_timeout_millis=2_000,
                ),
                log_exporter=OTLPLogExporter(
                    endpoint=f"{base_url}/v1/logs", timeout=2,
                ),
                batch=True,
                service_name=service_name,
            )
        except Exception:
            logger.warning("OpenTelemetry initialization failed")
            return None

    def close(self):
        for provider in (self.traces, self.metrics, self.logs):
            try:
                provider.shutdown()
            except Exception:
                logger.warning("OpenTelemetry shutdown failed")


class TelemetryMiddleware:
    """Trace HTTP entrypoints without reading either HTTP body."""

    def __init__(self, app, get_telemetry):
        self.app = app
        self.get_telemetry = get_telemetry

    async def __call__(self, scope, receive, send):
        telemetry = self.get_telemetry()
        path = scope.get("path", "")
        if (
            telemetry is None or scope["type"] != "http"
            or _SCOPE.get() is not None
        ):
            await self.app(scope, receive, send)
            return
        if path.startswith("/api/"):
            entrypoint = "rest"
        elif path == "/ui/analyze":
            entrypoint = "ui"
        elif path == "/mcp":
            entrypoint = "mcp"
        else:
            await self.app(scope, receive, send)
            return

        signals = RequestSignals(
            telemetry, entrypoint,
            analyzes_incident=path in ("/api/analyze", "/ui/analyze"),
        )
        token = _SCOPE.set(signals)
        status = 500

        async def send_with_status(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            with telemetry.tracer.start_as_current_span(
                "rcannon.request", kind=SpanKind.SERVER,
                record_exception=False, set_status_on_exception=False,
            ) as span:
                started = time.perf_counter()
                try:
                    await self.app(scope, receive, send_with_status)
                except BaseException:
                    signals.failed = True
                    raise
                finally:
                    error = signals.failed or status >= 400
                    attrs = {
                        "rcannon.entrypoint": entrypoint,
                        "rcannon.workflow": signals.workflow,
                        "rcannon.outcome": "error" if error else "ok",
                    }
                    span.set_attributes(attrs)
                    span.set_attribute("http.response.status_code", status)
                    if error:
                        span.set_status(StatusCode.ERROR)
                    if signals.analyzes_incident:
                        telemetry.requests.add(1, attrs)
                        telemetry.duration.record(
                            time.perf_counter() - started, attrs,
                        )
                    ids = span.get_span_context()
                    telemetry.log.emit(
                        body="RCAnnon request completed",
                        severity_number=(
                            SeverityNumber.ERROR if error
                            else SeverityNumber.INFO
                        ),
                        attributes={
                            **attrs,
                            "trace_id": f"{ids.trace_id:032x}",
                            "span_id": f"{ids.span_id:016x}",
                            "http.response.status_code": status,
                        },
                    )
        finally:
            _SCOPE.reset(token)


def set_workflow(workflow):
    signals = _SCOPE.get()
    if signals is not None and workflow in ("quick", "balanced", "deep"):
        signals.workflow = workflow


def safe_model(model, *secrets):
    """Keep model labels short and exclude configured credentials."""
    if (
        model and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127}", model)
        and not any(secret and secret in model for secret in secrets)
    ):
        return model
    return None


@contextmanager
def stage(name, *, metric=None, agent=None, model=None, peer=None):
    signals = _SCOPE.get()
    if signals is None:
        yield None
        return
    if name == "rcannon.mcp.analyze_incident":
        signals.analyzes_incident = True
    telemetry = signals.telemetry
    attrs = {"rcannon.workflow": signals.workflow}
    active_agent = agent or _AGENT.get()
    if active_agent is not None:
        attrs["rcannon.agent"] = active_agent
    if model is not None:
        attrs["gen_ai.request.model"] = model
    agent_token = _AGENT.set(active_agent)
    try:
        with telemetry.tracer.start_as_current_span(
            name,
            kind=SpanKind.CLIENT if peer else SpanKind.INTERNAL,
            attributes={**attrs, "peer.service": peer} if peer else attrs,
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            started = time.perf_counter()
            outcome = "ok"
            try:
                yield span
            except BaseException:
                span.set_status(StatusCode.ERROR)
                outcome = "error"
                if name.startswith("rcannon.mcp."):
                    signals.failed = True
                raise
            finally:
                span.set_attribute("rcannon.outcome", outcome)
                if metric is not None:
                    getattr(telemetry, metric).record(
                        time.perf_counter() - started,
                        {**attrs, "rcannon.outcome": outcome},
                    )
    finally:
        _AGENT.reset(agent_token)


def traced(name, **options):
    def decorate(function):
        @wraps(function)
        async def run(*args, **kwargs):
            with stage(name, **options):
                return await function(*args, **kwargs)
        return run
    return decorate


def usage(span, model, input_tokens, output_tokens):
    if span is None:
        return
    signals = _SCOPE.get()
    for kind, count in (("input", input_tokens), ("output", output_tokens)):
        if type(count) is int and count >= 0:
            span.set_attribute(f"gen_ai.usage.{kind}_tokens", count)
            attrs = {
                "gen_ai.token.type": kind,
                "rcannon.workflow": signals.workflow,
            }
            if model is not None:
                attrs["gen_ai.request.model"] = model
            if _AGENT.get() is not None:
                attrs["rcannon.agent"] = _AGENT.get()
            signals.telemetry.tokens.add(count, attrs)


def schema_valid(valid):
    signals = _SCOPE.get()
    if signals is not None:
        trace.get_current_span().set_attribute("rcannon.schema_valid", valid)
        signals.telemetry.schema.add(
            1, {"rcannon.workflow": signals.workflow, "valid": valid},
        )
