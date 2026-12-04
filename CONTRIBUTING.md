# Contributing to RCAnnon

Codex owns request understanding, planning, Git and GitHub operations, CI
status checks, and post-human-merge cleanup. For documentation, Codex also
drafts and owns the final wording of user-facing prose. Antigravity performs
coding and implementation work under Codex's direction, delegated through
Antigravity's non-interactive CLI, and applies agreed documentation edits to
repository files. The human owner sets direction, reviews and merges pull
requests, and decides when to close issues. See [AGENTS.md](AGENTS.md) for
the handoff sequence, product requirements, definition of done, and agent
attribution.

## Start the work

1. Codex reads this guide and tells the user which contribution steps apply
   before editing. Use English for project files, commits, issues, and pull
   requests.
2. Use an existing issue when it covers the work. Create one when the user
   requests it or when the work needs separate tracking, such as a
   substantial change or follow-up work. Small, self-contained changes can
   go straight to a pull request. When the work needs an issue, Codex
   checks that the GitHub CLI is available and runs `gh issue list`. When an
   issue is linked, Codex posts a comment before implementation with the
   planned scope and branch, and may note material blockers during work if
   useful. Issue closure requires the human owner's approval.
3. Codex runs `git fetch origin` and branches from current `origin/main` as
   `<type>/<issue-number>-<short-slug>` with an issue (for example,
   `docs/119-delivery-requirements`) or `<type>/<short-slug>` without one
   (for example, `docs/optional-issues`). Use the type prefixes listed
   below. Continue on the existing branch when updating an open PR.
   Preserve all uncommitted changes when switching branches.
4. Antigravity follows the test-first process under Codex's direction and
   verifies the result. Keep the change limited to the agreed scope.

## Develop and verify

Antigravity uses `uv` for Python execution and dependencies. The repository pins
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

## Documentation

- **Prose and repository edits:** Codex owns documentation scope, editorial
  voice, and drafting and final wording of user-facing prose, reviews claims
  against implementation and actual test results, and publishes via
  Git/GitHub. Antigravity keeps ownership of repository file edits, applies
  prose agreed with Codex, supplies implementation details and test evidence,
  and handles visual evidence when relevant.
- **Visual evidence and media handoff:** Skip visual handoff for text-only
  work. For scans, photos, and screenshots, extract visible text and labels;
  for recordings, provide timestamped steps; flag uncertainty and confirm
  exact commands, paths, and labels against source code, actual output, or
  original media. For headless media handoff, verify media access or use key
  frames and a transcript.
- **Diagrams and illustrations:** Use real screenshots and recordings for
  walkthroughs and editable diagrams for architecture. Generated illustrations
  and mockups may be used where useful and must be identified as such when
  readers could mistake them for real UI.

## Submit for review

Antigravity reports the implementation summary, affected files, and actual
test results to Codex. Codex reviews the pending changes and requests any
fixes from Antigravity. Once findings are resolved, stage only the
intended changes and commit using [Conventional
Commits](https://www.conventionalcommits.org/). Prefer multiple focused
commits on a branch (for example, separate commits for individual fixes
and features) rather than lumping everything into one commit, so each
logical change is captured in `CHANGELOG.md` and Release Please can
produce appropriate patch or minor releases. Include `Refs #N` or
`Closes #N` only when there is a linked issue, and include the actual
implementation contributors' trailers from [AGENTS.md](AGENTS.md).

Codex pushes, opens or updates the PR when the changes are complete, and
checks CI status. Link the issue when one exists, explain the change and
its purpose, and include the actual test results provided by Antigravity.
When an issue is linked, Codex posts a follow-up comment with the PR link,
a short summary, observed test and CI results, and any pending checks or
blockers. These updates are part of the contribution procedure. Codex
presents the PR URL to the human owner, who reviews and merges through
GitHub. Agents must never approve or merge a PR, enable auto-merge, bypass
branch protections, push directly to `main`, or rewrite shared history.

After a human merges the PR, Codex returns to `main`, runs
`git pull --ff-only`, and removes the merged local branch. Before starting
unrelated work, Codex returns to an up-to-date `main` and preserves any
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

Use [Semantic Versioning 2.0.0](https://semver.org/) for RCAnnon versions
throughout the documentation and release artifacts. Write stable versions as
`MAJOR.MINOR.PATCH`, without a leading `v`. Use the SemVer suffixes for
prereleases and build metadata when applicable. Versions below `1.0.0` are for
initial development. Release Please uses its default bump strategy: breaking
changes increase MAJOR, compatible features increase MINOR, and compatible
fixes increase PATCH.

Release eligibility covers runtime code under `src/`, including prompts,
Python and Docker packaging, and incidents under `examples/scenarios/`.
Changes limited to documentation, tests, or CI are excluded. Verify that
release automation implements these rules before enabling publication.

## Repository boundaries

- Keep secrets, API tokens, and kubeconfig files out of version control.
- Keep review and merge authority with the human owner, including changes
  to these contribution rules.
