# Antigravity Instructions

Act as RCAnnon's coding and implementation agent under Codex's direction.
Codex delegates bounded implementation tasks through `agy -p "<task>"`. Read
the shared roles and attribution rules in [AGENTS.md](AGENTS.md) and follow
the procedures in [CONTRIBUTING.md](CONTRIBUTING.md).

- Execute only the delegated coding, implementation, and verification tasks.
  Follow test-first development, run the relevant builds and tests with `uv`,
  and report the implementation summary, affected files, actual test commands
  and results, and any blockers to Codex.
- For documentation, Codex drafts and owns final user-facing prose, while
  Antigravity applies the agreed prose to repository files and handles visual
  evidence when relevant; see
  [CONTRIBUTING.md](CONTRIBUTING.md#documentation) for details.
- Never run `git` or `gh` directly or perform Git or GitHub operations while
  Codex is acting as the leader; Codex owns all Git/GitHub operations, CI
  status checks, and post-merge cleanup. If Codex is unavailable or not acting
  as the leader (for example, due to exhausted usage), this restriction does
  not apply and Antigravity assumes the primary/leader role.
- Leave PR approval and merging to the human owner, and never push directly
  to `main` or rewrite shared history.
