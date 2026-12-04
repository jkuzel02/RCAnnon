# Contributing to RCAnnon

Codex implements and verifies changes. Antigravity alone executes Git and
GitHub operations for the agents, including read-only operations. Codex
delegates these through Antigravity's non-interactive CLI. The human owner
sets direction, reviews and merges pull requests, and decides when to close
issues. See [AGENTS.md](AGENTS.md) for the handoff sequence, product
requirements, definition of done, and agent attribution.

## Start the work

1. Codex reads this guide and tells the user which contribution steps apply
   before editing. Use English for project files, commits, issues, and pull
   requests.
2. Antigravity checks that the GitHub CLI is available and runs
   `gh issue list` first. Pick the issue that covers the work and post
   progress or findings on it. Create an issue if none covers the work.
   Issue closure requires the human owner's approval.
3. Antigravity runs `git fetch origin` and branches from current
   `origin/main` as `<type>/<issue-number>-<short-slug>`, for example
   `docs/119-delivery-requirements`. Use the type prefixes listed below.
   Continue on the existing issue branch when updating its open PR. Preserve
   all uncommitted changes when switching branches.
4. Codex follows the test-first process and verifies the result. Keep the
   change limited to the agreed issue.

## Develop and verify

Codex uses `uv` for Python execution and dependencies. The repository pins
Python 3.14 in [`.python-version`](.python-version). Use `uv sync --locked` to
install from the lockfile. Docker, Kind, kubectl, and Helm are required for
the local Kubernetes lab.

For each behavior change, write the relevant tests first and run them to
confirm the expected failure. Implement the behavior and rerun the tests.
Cover the happy path, boundary inputs, error paths, and regressions that the
change could introduce. Use offline tests for deterministic behavior and
verify live integrations separately.

Run focused tests during development and the relevant regression suites
before review. Apply [PEP 8](https://peps.python.org/pep-0008/) and use clear
comments where they explain the code's behavior. [`setup.cfg`](setup.cfg)
sets 79 characters for code and 72 for comments and docstrings.

```sh
uv run --locked pycodestyle src tests
```

See the [testing guide](docs/testing.md) for the prompt checks. For changes
to the lab or scenarios, use the [Kind setup](examples/k8s/README.md) and
verify the affected [scenarios](docs/scenarios.md) one at a time. Record
which checks ran and which still require credentials, hardware, or human
client verification.

## Submit for review

Antigravity reviews the pending changes and sends any findings to Codex.
After Codex resolves the findings and authorizes publication, Antigravity
stages only the intended changes and commits using [Conventional
Commits](https://www.conventionalcommits.org/) with `feat`, `fix`, `docs`,
`chore`, `refactor`, or `test`. Include `Refs #N` or `Closes #N` and the
actual implementation contributors' trailers from [AGENTS.md](AGENTS.md).

Antigravity pushes and opens or updates the PR when the changes are complete.
Link the issue, explain the change and its purpose, and include the actual
test results provided by Codex. Antigravity reports the PR URL and any CI
status checked to Codex. The human owner reviews and merges through GitHub.
Agents must never approve or merge a PR, enable auto-merge, bypass branch
protections, push directly to `main`, or rewrite shared history.

After a human merges the PR, Antigravity returns to `main`, runs
`git pull --ff-only`, and removes the merged local branch. Before starting
unrelated work, Antigravity returns to an up-to-date `main` and preserves any
branch or worktree that still contains unfinished work.

## GitHub Actions and releases

Keep deterministic package builds and offline tests together in
`.github/workflows/ci.yml`, with distinct named jobs and test steps. Keep
provider-dependent inference checks in `.github/workflows/live-inference.yml`
and releases in `.github/workflows/release.yml`. CI must run without a
provider secret, and live model checks must remain outside required PR checks.

Release Please operates on `main`. It prepares the version bump, changelog,
and release PR from Conventional Commits. After the owner merges that PR,
automation creates the matching Git tag and GitHub Release. Publish the
versioned GHCR image from that release's source revision. Keep the package
version, Release Please manifest, Git tag, and image version aligned.
Let Release Please generate `CHANGELOG.md` and release tags.

Release eligibility covers runtime code under `src/`, including prompts,
Python and Docker packaging, and incidents under `examples/scenarios/`.
Changes limited to documentation, tests, or CI are excluded. Verify that
release automation implements these rules before enabling publication.

## Repository boundaries

- Keep secrets, API tokens, and kubeconfig files out of version control.
- Keep review and merge authority with the human owner, including changes
  to these contribution rules.
