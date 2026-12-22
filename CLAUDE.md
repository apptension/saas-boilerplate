### Dev flow bindings

Concrete values for this repo, in one place so every contributor — human or
agent — reads the same ones. Rows are matched by label, so update a row's
value when the thing it names changes, rather than its label.

A row reading `unknown` is an open question, not a thing this repo does
without. A fork of this repo owns none of these values by inheritance: fill
them in with your own, starting with `Board`.

| Binding            | Value                                                                                                                                                                                                                                                                                    |
| ------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Default branch     | `master`                                                                                                                                                                                                                                                                                 |
| Branching model    | GitHub flow — feature branches off `master`, pull requests based on `master`                                                                                                                                                                                                             |
| Code host          | GitHub                                                                                                                                                                                                                                                                                   |
| CI provider        | GitHub Actions (a legacy `bitbucket-pipelines.yml` is still in the tree)                                                                                                                                                                                                                 |
| Issue tracker      | GitHub Issues                                                                                                                                                                                                                                                                            |
| Stack              | Nx monorepo, pnpm (version pinned in `packageManager`), Node 22 and 24 in CI; React (`packages/webapp`, `packages/webapp-libs`); Django on Python `>=3.11`, uv-managed (`packages/backend`); Celery (`packages/workers`); AWS CDK (`packages/infra`); MCP server (`packages/mcp-server`) |
| Verification       | Per project via Nx: `pnpm nx run <project>:lint`, `:test`, `:build`, `:type-check` — e.g. `pnpm nx run webapp:lint`, `pnpm nx run backend:test`. Install with `pnpm install --include-workspace-root --frozen-lockfile --filter=<project>...`                                            |
| Verification skill | `.claude/skills/verify-saas-boilerplate/SKILL.md`                                                                                                                                                                                                                                        |
| Automated reviewer | `unknown`                                                                                                                                                                                                                                                                                |
| Commit convention  | Conventional Commits                                                                                                                                                                                                                                                                     |
| Specs and plans    | `unknown`                                                                                                                                                                                                                                                                                |
| Board              | **SaaS Boilerplate**, org `apptension`, project #2                                                                                                                                                                                                                                       |
| Task orchestrator  | none                                                                                                                                                                                                                                                                                     |
| Tracker statuses   | `unknown`                                                                                                                                                                                                                                                                                |

After editing any `project.json` or `nx.json`, run `pnpm nx reset` before verifying, or run the verification with `NX_DAEMON=false`. The Nx daemon caches the project graph, and a stale graph runs the old target's commands.
