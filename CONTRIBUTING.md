# Contributing

## Your first contribution

Try the [Agent 6 replay](README.md#try-it-without-installing-anything). If you know a little Python, you can investigate the decision without setting up the web app.

From the repository root with [Python and uv installed](docs/DEVELOPMENT.md#toolchain), run the existing encoder tests.

```sh
uv sync --project backend --locked
uv run --project backend --no-sync pytest backend/tests/test_q_learning.py -k encoding
```

In [test_q_learning.py](backend/tests/test_q_learning.py), use the existing `observation` helper with `food=1`, `nearby=29`, `money=50` and `in_range=False`. This simplifies the local food distribution to the total used by the encoder. Hold those values fixed. Predict the rows for energy 1, 19, 25 and 26, then check them with `encode_observation`. A useful test would explain why the first three energy values produce the same row and the last one changes it. Keep this exercise separate from changing the encoder or retraining a checkpoint.

To propose a contribution, describe the behavior, the smallest check that demonstrates it and what you expect to learn. Use the [work item template](.github/ISSUE_TEMPLATE/task.md) or [bug template](.github/ISSUE_TEMPLATE/bug.md). For a replay discrepancy, include the seed as a string, agent ID, tick, build and actual versus expected outcome. Keep private data out of reports. See [Security](SECURITY.md) for sensitive issues.

## Before opening a change

Read [AGENTS.md](AGENTS.md) and [the backlog](planning/BACKLOG.md). Agree on one task with the maintainer and confirm dependencies, approval status, acceptance criteria and affected files in the [handoff](planning/HANDOFF.md).

## Branches, worktrees and commits

- Use `main` as the integration branch. Create a short-lived branch such as `docs/sl-001-governance` or `feat/sl-003-world` from the approved base commit. A new worktree needs a base commit, so this workflow starts after initial history exists.
- Give each concurrent contributor a distinct branch and worktree. Record the base commit, task and planned files in the handoff. Coordinate overlapping contracts and integration files with the owner before editing. Sync against the approved base and rerun affected checks before review. See [Development](docs/DEVELOPMENT.md) for worktree commands.
- Write Conventional Commits, for example `docs(governance): establish SwarmLab rules`. Keep commits reviewable and identify the task ID in the PR and, when useful, in the commit body. Preserve user edits and history. Follow the [GitHub approval policy](AGENTS.md#approval-boundaries) and obtain authorization before removing another contributor's worktree.

## Review and quality gates

1. The owner approves the task and any required design decisions. The planner records scope and acceptance tests.
2. The implementer prepares the focused change, runs applicable checks, and records the commands and outcomes in the [PR template](.github/pull_request_template.md).
3. A reviewer independent of the implementation checks correctness, architecture, security and scientific validity. The reviewer inspects the diff and tests, and records findings with file references. Resolve critical findings and verify fixes.
4. A verifier runs or confirms required checks on the reviewed revision. Record failures, skips and blockers. Update the affected specifications, [status](planning/STATUS.md) and [handoff](planning/HANDOFF.md).
5. Integrate after the required evidence and review are present and the task calls for integration. Follow the [GitHub approval policy](AGENTS.md#approval-boundaries) and obtain owner approval before publication.

SL-002 owns CI configuration. Required gates will include lockfile-based installs, lint, type checks, backend and frontend tests, and builds. Add API/worker integration, browser end-to-end coverage and benchmark smoke as those surfaces land. [Testing](docs/TESTING.md) defines the checks and evidence per phase.

A task is complete when its acceptance criteria pass, the actual commands and results are recorded, docs agree with the change, independent review is recorded, required findings are resolved, and the handoff is current. Mark blocked verification as blocked and identify the next actor.
