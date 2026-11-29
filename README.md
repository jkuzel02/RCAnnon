<div align="center">

# RCAnnon

**Out-of-Cluster AI Root Cause Analysis for Kubernetes**
*Read-only. Blast-radius proof. Evidence-verified.*

[![GHCR Container Image](https://img.shields.io/badge/GHCR-container%20image-2496ED?style=flat-square&logo=docker&logoColor=white)](./docs/container-image.md)
[![Python and uv](https://img.shields.io/badge/Python-uv-3776AB?style=flat-square&logo=python&logoColor=white)](./pyproject.toml)
[![LangGraph Workflows](https://img.shields.io/badge/LangGraph-agentic%20workflows-111827?style=flat-square)](./docs/architecture.md)
[![License Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-16A34A?style=flat-square)](./LICENSE)

</div>

---

**RCAnnon** runs off-cluster on an independent management host. It captures a **redacted, read-only Kubernetes evidence snapshot** once, freezes it under a **single SHA-256 hash**.

Currently three comparable LangGraph workflows (`base`, `optimal`, and parallel multi-agent `mas`) are being tested over **exactly same evidence**.

| Common Pain Point | How RCAnnon Solves It |
| --- | --- |
| **In-cluster tools die during outages** | Runs independently on a **Docker Compose host** or inside a **separate management Kubernetes cluster**, with zero dependency on the target cluster's CNI, ingress, or monitoring stack. |
| **Ad-hoc debugging leaks cluster secrets** | Enforces strict `get` / `list` read-only RBAC and allowlisted namespaces—**never reads `Secret` values, runs `pod exec`, or mutates resources**, and scrubs bearer tokens before storage or inference. |
| **Agents invent causes over missing telemetry** | Deterministic claim validation in `mas` cross-checks cited `Kind/name` objects, logs, and metrics against the snapshot; missing signals surface honestly as `qualified` or `insufficient_evidence`. |

> *"So I Can't Run RCAnnon Inside a Kubernetes Cluster?"* - Of course you can, it is packed as container like any other. Just run RCAnnon in a [separate management cluster](docs/container-image.md#in-a-separate-management-kubernetes-cluster) with read-only access to the target cluster. Otherwiese if RCAnnon runs in the target cluster, the same outage could take it down as well.

## How It Works

Submit an incident through an API call. RCAnnon analyzes Kubernetes evidence collected with read-only access and reports any gaps it detects.

![Architecture overview](docs/diagrams/architecture.svg)

To dive deeper into the architecture, see the [architecture guide](docs/architecture.md).

## Three Workflows, One Snapshot

Select a model and send an `/rca` prompt to diagnose an incident or compare approaches side by side:

| Model Alias | Strategy | Model Calls | Output Contract | Strength |
| --- | --- | --- | --- | --- |
| `rcannon-base` | Single-agent free-form | **1** | Unconstrained Markdown diagnosis | Fast narrative baseline |
| `rcannon-optimal` | Structured single-agent | **1** | Schema-validated 5-field RCA JSON | Compact, deterministic single-call diagnosis |
| `rcannon-mas` | 3 parallel specialists -> coordinator | **4** | 5-field RCA + claim cross-checks | Separates config/events, logs/checks, and metrics before synthesis |

## Documentation

Ready to try or deploy RCAnnon? See [Getting Started](./docs/getting-started.md) for the quick start, live cluster setup, and user documentation.

## Security

RCAnnon isolates credentials, enforces read-only Kubernetes RBAC, and signs container releases with SLSA provenance; see [Security](./SECURITY.md) for our threat model, container posture, and vulnerability reporting process.

## Contributing

Contributions are welcome and appreciated! See [Contributing](./CONTRIBUTING.md) for our guidelines.

## License

Licensed under the [Apache License 2.0](./LICENSE).
