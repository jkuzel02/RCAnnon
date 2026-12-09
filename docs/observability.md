# Observability

RCAnnon can export OpenTelemetry metrics, traces, and request logs over
OTLP/HTTP. Export runs in the background. With no endpoint configured,
RCAnnon runs without telemetry exporters.

## Start the local stack

From the repository root, start the example and recreate RCAnnon with the
collector URL. Keep any Compose overlays you already use, for example
`-f examples/local-mcp/compose.yaml` for MCP.

```sh
docker compose -f examples/observability/compose.yaml up -d
OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 docker compose up -d
```

The example is for local Docker on Linux, following RCAnnon’s host-network
Compose setup. It requires an RCAnnon image that includes telemetry. To try
the checked-out source before a new image is published, start the app
directly with the environment from [Getting started](getting-started.md).

```sh
OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 \
  uv run --locked --env-file .env uvicorn rcannon.server:create_app --factory \
    --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Use one app instance on port 8000. Open
[Grafana](http://127.0.0.1:3000/dashboards) and select the **RCAnnon** folder.
Grafana and the OTLP ports bind to loopback. The collector accepts HTTP on
4318 and gRPC on 4317 and forwards metrics to Prometheus, logs to Loki,
and traces to Tempo. For another collector, set `OTEL_EXPORTER_OTLP_ENDPOINT`
to its OTLP/HTTP base URL and use `OTEL_EXPORTER_OTLP_HEADERS` for any
required headers. Keep authentication headers out of version control.

## Inspect a run

1. Run an RCA from the browser, REST API, or local MCP.
2. Open **RCAnnon · Live operations**. Allow about 10 seconds for metric export.
3. Open a trace from the recent traces table, a Loki trace link, or a
   latency exemplar when present. The trace shows evidence collection,
   workflow execution, model calls, and structured report postprocessing.

The dashboard shows request outcomes, duration, report schema validation,
and input and output token counts when the provider supplies usage.
Application and Uvicorn logs sent to stdout include trace and span IDs
when a span is active. Loki receives separate request summaries with
allowlisted metadata. Incident text, model output, pod logs, manifests,
kubeconfig data, request headers, and exception messages are excluded
from exported telemetry.

## Compare scenarios

Run the **Scenario evaluation** workflow manually with a scenario number
or `all`. It needs the `OPENAI_API_KEY` repository secret and uses the
configured `OPENAI_BASE_URL` and `OPENAI_MODEL` variables. The workflow
deploys one Kind scenario at a time and runs all three modes against the
same captured evidence. Download the `eval-results` artifact for the
per-scenario reports. Ground truth stays in the evaluation path.

For a local run, deploy a scenario using the
[scenario catalog](scenarios.md) and point
`RCANNON_KUBECONFIG_FILE` at the Kind kubeconfig.

```sh
OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 \
  uv run --locked --env-file .env python -m tests.benchmarks.runner \
    --scenario 01 --output eval-results.json
```

The **RCAnnon · Architecture evaluation** dashboard displays exported
benchmark results. GitHub-hosted jobs need a reachable OTLP/HTTP collector
configured through the `OTEL_EXPORTER_OTLP_ENDPOINT` repository variable.
Set the `OTEL_EXPORTER_OTLP_HEADERS` secret if it requires authentication.
Benchmark artifacts are available without a collector.

Exact cause matches compare structured cause text to the fixture. The
grounding and unsupported-citation scores check for verbatim citations in
the captured evidence. They are deterministic proxies. Paraphrases and
free-text Baseline reports require human review for semantic accuracy.

## Stop the example

Stop the stack with `docker compose -f examples/observability/compose.yaml down`.
Add `--volumes` to delete stored metrics, logs, traces, and Grafana state.
To disable export, clear `OTEL_EXPORTER_OTLP_ENDPOINT` and recreate RCAnnon
with the same Compose files you used to start it.
