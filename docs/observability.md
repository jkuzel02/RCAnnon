# Observability

RCAnnon can export OpenTelemetry metrics, traces, and request logs over
OTLP/HTTP. Export runs in the background. With no endpoint configured,
RCAnnon runs without telemetry exporters.

## Start the local stack

Start the observability stack from the repository root.

```sh
docker compose -f examples/observability/compose.yaml up -d
```

In the root `compose.yaml`, set `OTEL_EXPORTER_OTLP_ENDPOINT` directly
under `services.rcannon.environment`. Replace the existing value with the
local collector URL.

```yaml
OTEL_EXPORTER_OTLP_ENDPOINT: http://127.0.0.1:4318
```

Apply the environment change with `docker compose up -d`. Include the same
Compose files you normally use. For local MCP, run
`docker compose -f compose.yaml -f examples/local-mcp/compose.yaml up -d`.

The example is for local Docker on Linux, following RCAnnon’s host-network
Compose setup. Telemetry is available in RCAnnon `0.16.0` and later. To try
the checked-out source before a new image is published, start the app
directly with the environment from [Getting started](getting-started.md).

```sh
OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 \
  uv run --locked --env-file .env uvicorn rcannon.server:create_app --factory \
    --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Use one app instance on port 8000. Open the
[live operations dashboard](http://127.0.0.1:3000/d/rcannon-runtime).
Grafana, the flame-chart viewer, and the OTLP ports bind to loopback.
The collector accepts HTTP on
4318 and gRPC on 4317 and forwards metrics to Prometheus, logs to Loki,
and traces to Tempo. For another collector, use its OTLP/HTTP base URL in
`compose.yaml`. Supply any required authentication headers through
`OTEL_EXPORTER_OTLP_HEADERS` and keep those headers out of version control.

## Inspect a run

1. Run an RCA from the browser, REST API, or local MCP.
2. Open **RCAnnon · Live operations**. Allow about 10 seconds for metric export.
3. Choose a request by timestamp in **Recent traces**, then select its
   name or duration to open **Span timeline**. To open a specific trace,
   paste its ID into **Trace ID** and press Enter.

For the [Kind crash-loop example](getting-started.md#example-1-crashloopbackoff-orders-api),
select namespace `demo` and use the prompt there. Connectivity checks and
off-topic prompts skip evidence collection and model calls, so their traces
contain only the stages that ran. If the dashboard stays empty after a real
analysis, confirm that the RCAnnon container has the collector endpoint.

```sh
docker compose exec rcannon printenv OTEL_EXPORTER_OTLP_ENDPOINT
```

The dashboard shows request outcomes, duration, report schema validation,
and input and output token counts when the provider supplies usage.
The screenshot shows live Quick, Balanced, and Deep requests against the
Kind `demo/orders-api` crash loop, with a Deep trace open below the request
table and logs.

![Grafana Live operations dashboard with request logs, a selected Deep span timeline, latency, and token usage](figures/observability-live-operations.png)

Application and Uvicorn logs sent to stdout include trace and span IDs
when a span is active. Loki receives separate request summaries with
allowlisted metadata. Incident text, model output, pod logs, manifests,
kubeconfig data, request headers, and exception messages are excluded
from exported telemetry.

### Follow a trace

The **Span timeline** panel works in the example's anonymous Grafana
session. In this Deep run, evidence collection finishes before the four
specialist spans overlap. The report synthesizer follows them, then
postprocessing prepares the structured result. Select a span to inspect
its timing and attributes.

The request in the flame chart below took **11.6 s**. Evidence took
**46 ms**. Events was the slowest parallel specialist at **7.68 s**,
followed by **3.88 s** for synthesis. The chart shows where the time went
without adding up the overlapping specialist durations.

Use **Open flame chart** on the **Span timeline** panel to open the selected
Tempo trace in the local viewer on port 3001. Bars preserve their actual
start and end times. Parallel spans stay on separate rows.
Use **Find a trace** in the dashboard toolbar to choose a recent request
or enter a trace ID in the viewer.

![Flame chart of a live Deep RCA trace showing overlapping specialists and subsequent synthesis](figures/observability-deep-flame.svg)

### See service dependencies

The **Service map** in Live operations shows calls observed in the selected
time range. Tempo derives the edges from outgoing spans and writes them to
Prometheus. The Kubernetes API and model provider appear as external
dependencies. Open an individual trace to see client-side timings, since
those services do not send server spans to this stack. Generate new RCA
traffic to populate the map after upgrading.

![Grafana service map showing RCAnnon calling the Kubernetes API and model provider](figures/observability-service-map.png)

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

The [Architecture evaluation dashboard](http://127.0.0.1:3000/d/rcannon-evaluation)
shows benchmark scores, latency, token usage, and per-scenario comparisons.
Use **Architecture evaluation** and **Live operations** in the dashboard
toolbar to switch between the two views.
The screenshot shows live results for Kind scenarios 01, 03, 07, and 10.
Balanced and Deep hit a provider rate limit in scenario 10, so only Quick
produced a completed result for that scenario.

![Grafana Architecture evaluation dashboard with benchmark scores, latency, token usage, and per-scenario results](figures/observability-architecture-evaluation.png)

GitHub-hosted jobs need a reachable OTLP/HTTP collector
configured through the `OTEL_EXPORTER_OTLP_ENDPOINT` repository variable.
Set the `OTEL_EXPORTER_OTLP_HEADERS` secret if it requires authentication.
Benchmark artifacts are available without a collector.

Exact cause matches compare structured cause text to the fixture. The
grounding and unsupported-citation scores check for verbatim citations in
the captured evidence. These checks are sensitive to wording. In the
captured runs for scenarios 01 and 03, all three modes identified the
fixture's cause even though the structured reports had zero exact matches.
Review the reports when judging semantic accuracy or evidence correctness.

| Kind scenario | What the live reports identified |
| --- | --- |
| 01 · Memory limit | All three modes identified a 128 MiB allocation in a container limited to 64 MiB. |
| 03 · Startup configuration | All three modes identified the unsupported `APP_MODE` from the `settings` ConfigMap. |
| 07 · Readiness probe | All three modes identified `/readyz` returning 404 because the app serves `/ready`. Deep used 30,712 input tokens and took 13.47 s. Quick reached the same cause with 8,917 input tokens in 7.71 s. |
| 10 · Service DNS | Quick identified the unresolved hostname in `DEPENDENCY_URL`. The specific misspelling was redacted in the evidence. |

## Stop the example

Stop the stack with `docker compose -f examples/observability/compose.yaml down`.
Add `--volumes` to delete stored metrics, logs, traces, and Grafana state.
To disable export, set `OTEL_EXPORTER_OTLP_ENDPOINT: ""` in the root
`compose.yaml` and recreate RCAnnon with the same Compose files you used to
start it.
