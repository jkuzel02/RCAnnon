# Kubernetes RCA Prompts

The system prompts live in [`src/rcannon/prompts/`](../src/rcannon/prompts/) because the LangGraph workflows load them at runtime and the container image ships them. They are used to run and benchmark single-agent and multi-agent Root Cause Analysis (RCA) on the incident scenarios in [`scenarios/`](scenarios.md).

## Overview

| Path | Approach | Description |
| --- | --- | --- |
| [`base.md`](../src/rcannon/prompts/base.md) | **Single-Agent (Baseline)** | Minimal 1-sentence prompt asking for incident RCA from `context` without structured prompt engineering techniques. |
| [`optimal.md`](../src/rcannon/prompts/optimal.md) | **Single-Agent (Optimized)** | Structured single-agent prompt applying all 6 prompt engineering components (`Persona/Role`, `Context/State`, `Instructions/Tasks`, `Constraints`, `Few-shot Examples`, `Expected Format of Output`). |
| [`mas/`](../src/rcannon/prompts/mas/) | **Multi-Agent System (MAS)** | Coordinator + 3 domain specialist prompts (`k8s-config-events`, `logs-connectivity`, `metrics-telemetry`) for distributed RCA. |

## Multi-Agent System (MAS)

Three specialists analyze the incident in parallel. The coordinator uses their reports and the incident context to produce the final root cause analysis.

![Three parallel specialists analyze one incident snapshot. The coordinator combines their reports and returns a validated RCA.](diagrams/mas-workflow.svg)

[Editable Draw.io source](diagrams/mas-workflow.drawio)

| File | Agent Role | Focus Domain & Specialization |
| --- | --- | --- |
| [`coordinator.md`](../src/rcannon/prompts/mas/coordinator.md) | **Lead Incident Commander & Synthesizer** | Orchestrates the investigation, correlates domain findings, resolves conflicting symptoms (e.g., distinguishing symptoms like `CrashLoopBackOff` from root causes), and outputs the final `root-cause` JSON. |
| [`k8s-config-events.md`](../src/rcannon/prompts/mas/k8s-config-events.md) | **K8s Configuration & Events Specialist** | Audits workload manifests, resource requests/limits, probe paths/budgets, Service selectors, target ports, RBAC verbs, NetworkPolicy rules, and cluster events (`OOMKilling`, `FailedScheduling`, `Unhealthy`). |
| [`logs-connectivity.md`](../src/rcannon/prompts/mas/logs-connectivity.md) | **Logs & Connectivity Specialist** | Analyzes stdout/stderr logs (current and pre-crash), memory allocation progression, startup phases, dependency errors, DNS resolution, and TCP/probe checks. |
| [`metrics-telemetry.md`](../src/rcannon/prompts/mas/metrics-telemetry.md) | **Metrics & Telemetry Specialist** | Evaluates Prometheus time series, container memory cgroup saturation, CPU throttling periods, node capacity limits, and timestamp alignment across observation windows. |

## Prompt Design Methodology

All prompts follow the **6-component prompt architecture**:
1. **Persona/Role:** Defines the specific diagnostic domain, authority, and perspective.
2. **Context/State:** Delineates input boundaries, strictly enforcing that empty lists (`[]`) represent uncollected observations rather than measured zeroes.
3. **Instructions/Tasks:** Step-by-step diagnostic procedures mapped directly to Kubernetes operational failure modes.
4. **Constraints:** Eliminates hallucinations, prohibits superficial status-level diagnoses, and enforces strict JSON output contracts.
5. **Few-shot Examples:** Illustrates domain-specific inputs and expected reasoning.
6. **Expected Format of Output:** Machine-parseable JSON schemas ensuring seamless inter-agent communication and benchmark validation.

## Benchmark Evaluation & Ground Truth Contract

The final output produced by `coordinator.md` mirrors the evaluator-only `root-cause` schema defined across the cases in `scenarios/*/rca.json`:

```json
{
  "cause": "Specific fault and affected resource or configuration field",
  "causal_chain": "How the fault produces the observed problem",
  "supporting_evidence": [
    "Observable fact 1",
    "Negative proof / excluded alternative 2"
  ],
  "remediation": "Recommended correction",
  "recovery_check": "Observable condition confirming recovery"
}
```
