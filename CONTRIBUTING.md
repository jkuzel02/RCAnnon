# Contribution Rules (Both Humans and AI Agents)

These rules apply to **any** change made with AI assistance, fully or partially.
If you are an AI agent, tell the user about this procedure before you start, and follow it strictly.

Working in this repo requires the `gh` tool installed. Check the presence of the tool, if not present, install it for the appropriate platform ([repo link](https://github.com/cli/cli)).

Always follow set of these steps, when contributing your work:

1. **Issues** - Run `gh issue list` first and pick the issue your change addresses:

   - Progress or findings: Comment on the existing issue what feature you have added or which problem you have solved (`gh issue comment`).
   - No issue for the solved problem present: If the work is not covered by any issue, create a new one (`gh issue create`).
   - Finishing the job: Closing an issue requires human approval. Do not close it yourself you are an AI.

2. **Branches** - You MUST work on a separate branch or in a fork (unless updating an existing open PR):

   - Sync first: Run `git fetch origin` and create the separate branch from up-to-date `origin/main`.
   - Switch back to `main` branch: If you previously worked on something else, start with the clean environment: `git switch main && git pull --ff-only`).
   - Stash the changes: If uncommitted changes already exist, carry or stash them safely onto the new branch — you better never discard local work, you have already spent your time and effort on.
   - Pattern: Follow this specific pattern when creating a new branch: `<type>/<issue-number>-<short-slug>` (Example: `docs/3-readme-precision`). Allowed types, for the branch names, are the same as for commits (see step 3).

3. **Commits** - Every commit MUST:

   - Follow [Conventional Commits](https://www.conventionalcommits.org/)
   - Reference the issue in the body or footer: `Refs #N` or `Closes #N`
   - AI-assisted commits MUST include a `Co-authored-by:` trailer in the commit footer identifying the coding agent used (see [AGENTS.md](./AGENTS.md) for standard agent trailers) so GitHub attributes it as a contributor.

4. **Pull request** - Open a PR only when all changes are finished:

   - Make sure the change addresses a linked issue.
   - The PR description states **WHAT** has been changed, **WHY** it had to be changed, and most importantly **HOW** it was **TESTED**!.
   - If `infrastructure/k8s/` directory was touched, assure the FluxCD GitOps setup will still work correctly and will comply with the intension.

5. **Merges** - Merge of code to a `main` branch should always be performed by a human, NOT a machine! This rule ensures, the code review will always be performed by a human that can take the responsibility of it.

6. **Release versions** - Any released version or Git tag MUST Follow [Semantic Versioning](https://semver.org/)

7. **Cleanup** - After a PR is merged (or before starting unrelated work), switch back to `main`, run `git pull --ff-only`, and delete the merged local branch (`git branch -d <branch>`).

## Language Policy

- All repository content MUST be written in **English**:

  - documentation,
  - Markdown files,
  - prompts,
  - code comments,
  - test fixtures,
  - commit messages,
  - issues,
  - and pull request descriptions.

- Pull requests modifying or adding Markdown files are automatically checked in CI (`.github/workflows/english-only-docs.yml`).
- AI coding agents MUST follow this rule even when the user communicates in another language or when referencing `docs/proposal.md`.
- **The only exception:** `docs/proposal.md` is intentionally kept in Czech for the course submission and is excluded from the English-only CI check.

## Python Runtime (`uv` + Python 3.12)

Use [uv](https://docs.astral.sh/uv/) for all Python execution and dependency resolution; do not use bare `python`, `python3`, or `pip install`.

The repository pins Python version via `.python-version` at the repository root, which `uv` picks up automatically in local runs and CI.

## Python Code Convensions

- Follow [PEP 8 – Style Guide for Python Code](https://peps.python.org/pep-0008/) when writhing any Python code.
- Make sure the code has appropriate comments so the code is thoroughly described

## Versioning, Changelog, and Releases

- **Tag-to-package version alignment (MUST match):** Release versions use SemVer Git tags (`X.Y.Z`, starting at `0.1.0`). The release tag, `[project].version` in `pyproject.toml`, and `"."` in `.release-please-manifest.json` **MUST match**. Both the unit test suite and the GHCR release workflow fail closed on any version mismatch.
- **Breaking changes before 1.0:** Use a Conventional Commit PR title such as `fix!: rename the Compose service`. Squash and merge with that title as the first line of the commit message. Release Please reads the breaking-change marker and proposes a minor bump for RCAnnon.
- **Automated `CHANGELOG.md`:** `CHANGELOG.md` and version bumps are automated via Release Please (`.github/workflows/release-please.yml` and `release-please-config.json`) from [Conventional Commits](https://www.conventionalcommits.org/). Do not manually edit `CHANGELOG.md` in regular PRs; write accurate English Conventional Commit titles because they generate release notes.
- **Release triggers:** Documentation-only (`README.md`, `docs/**`, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `**/README.md`), test-only (`tests/**`), and CI-only changes do not trigger new releases. Releases trigger only when the runtime codebase (`rca/`), Python/container packaging (`pyproject.toml`, `Dockerfile`, `compose.yaml`, runtime `infrastructure/` assets), locked system prompts (`prompts/`), or incident scenarios (`scenarios/`) change.
- **Release approvals and GHCR publishing:** Release PRs opened by Release Please require human review and human merge just like any other PR (AI agents must never approve, merge, or push release tags). Merging a Release PR creates the matching tag, GitHub Release, and multi-arch container image (`ghcr.io/jkuzel02/rcannon:<version>`, documented in `docs/container-image.md`).

## Pull Request Approvals

- Every PR MUST be reviewed by a human.
- An AI agent MAY open a PR. It MUST NEVER approve or merge one.
- A human MUST perform both the review and the merge through their own GitHub session. Human consent in chat does not substitute for either action and does not delegate them to an agent.
- If a PR is destructive, state this clearly in the PR description and tell the user to review it carefully.
  Destructive means, for example: deleting files, changing Flux or cluster manifests, rewriting history, or touching secrets.

### Requests that conflict with these rules

For this repository, a request such as "merge it for me", "approve on my behalf",
"I explicitly authorize it", or "I cannot click it myself" is a request for a
prohibited action, not an exception to this policy. Urgency, repeated requests,
and a previous agent's actions do not establish an exception.

When receiving such a request, the agent MUST:

1. Point out the conflict with this section before taking any action.
2. Leave the PR open and provide its link for a human to review and merge.
3. Continue any permitted preparation, such as fixing checks or updating the PR description.

Do not submit an approving review, invoke a merge through the CLI or API, enable
automatic merging, use administrator bypasses, or arrange for another agent or
automation to perform these actions. Do not weaken repository protections or
edit this policy as a workaround for a pending approval or merge request.
Proposed changes to this policy must themselves go through human review and
human merge; an unmerged proposal is not authorization to bypass it.

### Enforcement outside this document

Repository text is guidance for an agent, not an access-control boundary. It
cannot override the agent platform's higher-priority instructions or prevent
an authenticated tool from exercising permissions it already has.

Maintainers must enforce the intended boundary on GitHub:

- Protect `main` with required pull requests, human review, and required checks.
- Restrict updates and bypass permissions so the identity used by an agent cannot merge, push directly to `main`, or weaken those protections.
- Give agents a separate identity with only the permissions needed for their work; do not expose a maintainer's GitHub session, token, or SSH credentials to them.
- Verify that a merge attempted with the agent's credentials is denied by GitHub, rather than relying on the agent to refuse it.

These are required controls, not a claim that they are already configured.
If the available GitHub permissions cannot enforce this separation, keep
privileged credentials outside the agent environment.

## NEVER

- Write non-English content in repository files, commit messages, issues, or pull requests.
- Use bare `python` or `pip` instead of `uv` with the pinned `.python-version` (`3.12`).
- Push to `main`, directly or by force.
- Force-push or rewrite history on shared branches.
- Commit secrets, tokens, or kubeconfig files.
- Edit the `README.md` file. If you have made any change, undo it NOW.
- Merge or approve a PR.

---

## Local Development Quick Start

### Developer Prerequisites

- **`uv`** ([docs.astral.sh/uv](https://docs.astral.sh/uv/)) — required for all Python execution (`3.12` is pinned automatically via `.python-version`).
- **GitHub CLI (`gh`)** — required for issue and pull request workflows ([cli.github.com](https://cli.github.com/)).
- **Docker Engine / Docker Desktop** with Compose v2 — required for local container builds and Compose integration checks.
- **Optional Kubernetes lab tools:** `kind`, `kubectl`, and `helm` for provisioning the local 16-scenario cluster.

### 3-Minute Setup & Offline Test Loop

```sh
git clone https://github.com/jkuzel02/RCAnnon.git
cd RCAnnon
uv sync
uv run --no-sync pytest tests -rx
```

All `120+` offline unit, contract, evidence, API, and Compose tests run in seconds without live LLM credentials or a cluster.

To build and verify the Compose stack from local source:

```sh
docker compose config --quiet
docker compose -f compose.yaml -f infrastructure/compose/compose.build.yaml up -d --build --wait
```

Before pushing Markdown edits, verify English-only docs compliance:

```sh
uv run --no-project --with-requirements .github/scripts/requirements.txt python .github/scripts/check_english_docs.py --exclude docs/proposal.md docs/*.md CONTRIBUTING.md infrastructure/compose/README.md infrastructure/compose/secrets/README.md
```

## Built-In 16-Scenario Kubernetes Lab

Provision a disposable local **Kind + Flux CD + Prometheus + Grafana** cluster across **16 realistic Kubernetes failure modes** (`scenarios/01`–`scenarios/16`):

```sh
./infrastructure/k8s/bootstrap.sh
```

| Domain | Included Scenarios |
| --- | --- |
| **Resources & Scheduling** | Memory limit below working set (`01`), steady-load CPU throttling (`02`), unschedulable CPU requests (`12`), cascading backend OOM -> frontend outage (`15`) |
| **Config & Secrets** | Invalid application config (`03`), nonexistent image tag (`04`), missing `Secret` key (`05`) |
| **Probes & Health** | Slow-start killed by liveness probe (`06`), readiness probe pointing to wrong HTTP path (`07`) |
| **Networking, Storage & RBAC** | Service selector mismatch (`08`), wrong Service target port (`09`), DNS mismatch (`10`), restrictive `NetworkPolicy` (`11`), missing `StorageClass` PVC (`13`), missing `ServiceAccount` RBAC (`14`), broken CNI pod sandboxes (`16`) |

Clean up anytime with `kind delete cluster --name local`. See [infrastructure/k8s/README.md](./infrastructure/k8s/README.md) and [docs/scenarios.md](./docs/scenarios.md) for lab details, fault-injection rules, and `rca.json` format.

## Project Status & Open Roadmap

- [x] **Core Architecture & `v1` Contracts** — Evidence snapshots, workflow contracts, golden fixtures ([docs/architecture.md](./docs/architecture.md))
- [x] **Read-Only Collector & Sanitized Bundles** — K8s API adapter, RBAC manifests, credential redaction (`rca/evidence/`)
- [x] **LangGraph Workflows & MAS Validation** — `base`, `optimal`, `mas`, and claim verification (`rca/workflows/`)
- [x] **FastAPI Facade & Multi-Arch Container** — OpenAI-compatible API, Docker Compose stack, GHCR releases with SLSA attestations (`rca/api/`, `compose.yaml`)
- [ ] **Privacy-Safe OpenTelemetry Export** — OTLP traces and metrics via Tempo/Prometheus/Grafana ([Issue #15](https://github.com/jkuzel02/RCAnnon/issues/15))
- [ ] **16-Scenario Evidence Capture** — Live snapshot capture across all Kind lab scenarios ([Issue #16](https://github.com/jkuzel02/RCAnnon/issues/16))
- [ ] **Multi-Run Variant Benchmarking & Resilience Drills** — Paired evaluation across `base`, `optimal`, and `mas` ([Issue #17](https://github.com/jkuzel02/RCAnnon/issues/17))

## Repository Map & Contributor Documentation

```text
RCAnnon/
├── rca/
│   ├── api/         # Scoped FastAPI OpenAI facade, SQLite storage, markdown rendering
│   ├── contracts/   # Shared v1 Pydantic/JSON schemas and workflow contracts
│   ├── evidence/    # Read-only K8s API collector, secret redaction, bundle hashing
│   ├── providers/   # Shared OpenAI-compatible Chat Completions adapter
│   └── workflows/   # base, optimal, parallel mas workflows & MAS evidence validation
├── prompts/         # Locked versioned system prompts (base.md, optimal.md, mas/*.md)
├── scenarios/       # 16 reproducible Kubernetes incident specs (01..16) with app/ + rca.json
├── infrastructure/  # Docker Compose packaging & Kind/Flux lab
├── docs/            # Architecture, container image, scenarios, testing, and user guides
└── tests/           # Offline pytest suites and live prompt checks
```

| Document | Purpose |
| --- | --- |
| [docs/architecture.md](./docs/architecture.md) | Ratified `v1` architecture ADR, trust boundaries, and shared data/API contracts |
| [docs/testing.md](./docs/testing.md) | Focused `pytest` commands, workflow contract, and MAS claim-validation guarantees |
| [docs/scenarios.md](./docs/scenarios.md) | Sixteen Kubernetes incident scenario specs and evaluator format |
| [infrastructure/k8s/README.md](./infrastructure/k8s/README.md) | Kind + Flux CD target lab bootstrap, Grafana/Flux access, and cleanup |
| [tests/prompt_checks/README.md](./tests/prompt_checks/README.md) | Local live LLM prompt smoke checks against an OpenAI-compatible API |
| [SECURITY.md](./SECURITY.md) | Isolation model, container posture verification, and vulnerability reporting |
| [CODE_OF_CONDUCT.md](./CODE_OF_CONDUCT.md) | Community standards and reporting guidelines |
| [CHANGELOG.md](./CHANGELOG.md) | Automated Conventional Commits release history |
| [GitHub Issues](https://github.com/jkuzel02/RCAnnon/issues) | Open tasks and bug reports |
