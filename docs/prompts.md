# Kubernetes RCA Prompts

The system prompts live in [`src/rcannon/prompts/`](../src/rcannon/prompts/).

| Path | Approach | Description |
| --- | --- | --- |
| [`baseline.txt`](../src/rcannon/prompts/baseline.txt) | **Single Baseline Agent** | A one-sentence prompt vaguely asking for an RCA from the incident context. |
| [`optimal.md`](../src/rcannon/prompts/optimal.md) | **Single Optimized Agent** | A structured prompt with use of prompt engineering techniques. |
| [`mas/`](../src/rcannon/prompts/mas/) | **Multi-Agent System (MAS)** | A workflow using four parallel specialist agents, followed by a report synthesizing agent.<br/>Prompt engineering techniques were used for all four agents. |

Baseline, Optimal, and the MAS prompts can be exercised directly against a live model using [pytest](testing.md#prompt-tests).

The MAS prompts define the roles and report formats for the implemented LangGraph workflow.

## Optimal Prompt

Optimal takes one JSON payload with a `context` object containing `incident`, `time_window`, `resources`, `events`, `logs`, `metrics`, and `checks`. It asks the model to audit Kubernetes configuration, correlate the observed signals, and identify the underlying fault. If key evidence is missing, the model should say the cause could not be determined.

The prompt demonstrates three cases: image pull failure, Service selector mismatch, and a CPU request that exceeds node capacity. It returns one raw JSON object in the [final RCA format](#final-rca-format).

## Multi-Agent System (MAS)

In the MAS workflow, the Configuration, Networking, Events, and Telemetry specialists analyze evidence from the same incident snapshot in parallel. The Report Synthesizer checks their findings against the full incident context and produces the final RCA.

![One incident snapshot feeds Configuration, Networking, Events, and Telemetry in parallel. The Report Synthesizer uses their reports and the full incident context to produce the final RCA.](diagrams/mas-workflow.svg)

| Agent | Input fields | Responsibility |
| --- | --- | --- |
| [**Configuration Specialist**](../src/rcannon/prompts/mas/01-config.md) | `resources` | Audit workload manifests, probes, RBAC, and storage configuration, including PVCs, PVs, StorageClasses, and CSI driver references. |
| [**Networking Specialist**](../src/rcannon/prompts/mas/02-network.md) | `resources`, `checks`, `flow_logs` | Trace traffic through Services, EndpointSlices, Ingress, Gateway API, CNI, and service meshes. Evaluate NetworkPolicy and use protocol evidence to distinguish resolution, transport, handshake, and application failures. |
| [**Events Specialist**](../src/rcannon/prompts/mas/03-events.md) | `logs`, `events` | Correlate container logs and Kubernetes events to reconstruct startup, restart, scheduling, and volume failures. |
| [**Telemetry Specialist**](../src/rcannon/prompts/mas/04-telemetry.md) | `metrics`, `time_window`, `resource_limits` | Assess CPU throttling, memory usage, scheduling capacity, and storage I/O or capacity when measured. |
| [**Report Synthesizer**](../src/rcannon/prompts/mas/report-synthesizer.md) | `context`, `agent_reports` | Verify claims against raw evidence, reconcile conflicting findings, and produce the final RCA. Identify gaps when the cause cannot be determined. |

Each specialist returns one JSON report with an `agent` identifier. In table order, those identifiers are `configuration`, `networking`, `events`, and `telemetry`. The Report Synthesizer accepts the available reports and the full incident context, which can include optional `flow_logs`. It can reach a diagnosis when some reports are missing if the raw evidence supports it.

## Prompt Design Methodology

The optimized prompt and MAS prompts use six components.

1. **Persona** defines the diagnostic role and its scope.
2. **Context** describes the inputs. An empty evidence list (`[]`) indicates that the source was uncollected.
3. **Task** describes what the model should examine and report.
4. **Constraints** require evidence-based findings, protect secret values, and specify raw JSON output.
5. **Few-shot examples** give three input/output pairs per prompt.
6. **Output format** lists the fields used by downstream consumers and benchmark checks.

## Final RCA Format

Optimal and the Report Synthesizer return the same five fields used in the `root-cause` records in `examples/scenarios/*/rca.json`. Those records serve as benchmark ground truth.

```json
{
  "cause": "Specific fault and affected resource or configuration field",
  "causal_chain": "How the fault produces the observed problem",
  "supporting_evidence": [
    "Observable fact 1",
    "Evidence ruling out an alternative, when available"
  ],
  "remediation": "Recommended correction",
  "recovery_check": "Observable condition confirming recovery"
}
```
