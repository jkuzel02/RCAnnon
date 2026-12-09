# Contributing to RCAnnon

The human owner sets direction, reviews and merges pull requests, and decides
when to close issues. See [AGENTS.md](AGENTS.md) for the contribution workflow
and project requirements.

## Start the work

1. Read this guide and tell the user which contribution steps apply
   before editing. Use English for project files, commits, issues, and pull
   requests.
2. Use an existing issue when it covers the work. Create one when the user
   requests it or when the work needs separate tracking, such as a
   substantial change or follow-up work. Small, self-contained changes can
   go straight to a pull request. When the work needs an issue, check that
   the GitHub CLI is available and run `gh issue list`. For linked issues,
   post the planned scope and branch before implementation and report
   material blockers as needed. Issue closure requires the human owner's
   approval.
3. Run `git fetch origin` and branch from current `origin/main` as
   `<type>/<issue-number>-<short-slug>` with an issue (for example,
   `docs/119-delivery-requirements`) or `<type>/<short-slug>` without one
   (for example, `docs/optional-issues`). Continue on the existing branch
   when updating an open PR.
   Preserve all uncommitted changes when switching branches.
4. Follow the test-first process and verify the result. Keep the change
   limited to the agreed scope.

## Develop and verify

Use `uv` for Python execution and dependencies. The repository pins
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

- **Prose:** Verify user-facing claims against implementation and observed
  test results.
- **Visual evidence:** Extract visible text and labels from scans, photos,
  and screenshots. Provide timestamped steps for recordings. Flag uncertainty
  and confirm commands, paths, and labels against source code, actual
  output, or original media. Use key frames and a transcript if the original
  recording is unavailable.
- **Diagrams and illustrations:** Use real screenshots and recordings for
  walkthroughs and editable diagrams for architecture. Generated illustrations
  and mockups may be used where useful and must be identified as such when
  readers could mistake them for real UI.

## Submit for review

Review the diff and record actual test results. Stage only the
intended changes and commit using [Conventional
Commits](https://www.conventionalcommits.org/). Prefer multiple focused
commits on a branch (for example, separate commits for individual fixes
and features) rather than lumping everything into one commit, so each
logical change is captured in `CHANGELOG.md` and Release Please can
produce appropriate patch or minor releases. Include `Refs #N` or
`Closes #N` only when there is a linked issue, and include the actual
implementation contributors' trailers from [AGENTS.md](AGENTS.md).

Push the branch, open or update the PR, and check CI status. Link the issue
when one exists, explain the change and its purpose, and report test results.
When an issue is linked, post a follow-up comment with the PR link,
a short summary, observed test and CI results, and any pending checks or
blockers. Present the PR URL to the human owner, who reviews and merges
through GitHub. Agents must never approve or merge a PR, enable auto-merge, bypass
branch protections, push directly to `main`, or rewrite shared history.

After a human merges the PR, return to `main`, run
`git pull --ff-only`, and remove the merged local branch. Before starting
unrelated work, return to an up-to-date `main` and preserve any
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
