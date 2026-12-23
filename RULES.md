# Engineering and research rules

These repository rules apply to humans and coding agents. Start at [AGENTS.md](AGENTS.md).

## Architecture and implementation

- Keep the simulation synchronous, headless and independent of the API, persistence, background runner and frontend. Pass typed, immutable observations across the policy boundary. Use explicit transitions and seeded, separately owned random streams.
- Keep CPU and local execution available without paid services. Use a modular monolith. Track proposed changes to boundaries, scientific contracts or the approved stack in an ADR before implementation.
- Prefer existing abstractions, small cohesive changes and explicit types at module boundaries. Check backward compatibility of stored configurations, checkpoints, artifacts and clients when changing schemas. Version contracts and document migrations.
- Use only justified dependencies. Record purpose, license and platform support. Select compatible stable versions and commit applicable lockfiles. Require owner approval before adopting a paid dependency or external service.

## Verification and scientific integrity

- Run applicable checks from [Testing](docs/TESTING.md) and record exact commands, environment, and actual outcomes. Pair behavioral changes with tests that catch regressions. Document skipped or blocked checks and their effect.
- Version the scenario, parameters, seeds, policy, algorithm, checkpoints and evaluation protocol. Record build and hardware provenance. Compare matched starting conditions and fair baselines on paired held-out seeds.
- Separate training, tuning, frozen evaluation and online adaptation. Freeze evaluation learning and exploration. Report distributions, uncertainty, failures and limitations. A learned policy has no obligation to outperform a heuristic.
- Report only observed runs and measured performance. Label estimates, targets, fixtures and analytical examples explicitly. Synthetic results cannot establish real-world predictive validity.

## Security and state

- Validate inputs at trust boundaries. Bound compute, concurrency, queue depth, artifact size and streaming work. Use atomic artifact publication and reconcile interrupted runs.
- Keep execution on loopback by default. Use explicit origin allowlists and safe artifact paths. Treat checkpoints as untrusted data and use data-only formats.
- Keep credentials, personal information and local artifacts out of Git, logs and sample data. Use [SECURITY.md](SECURITY.md) for private reporting.

## Changes and approval

- Scope each change to one backlog ID. Preserve unrelated work. Use isolated branches and worktrees for parallel tasks. Follow [CONTRIBUTING.md](CONTRIBUTING.md) for Conventional Commits, review and evidence.
- Update the canonical specification and its dependents when a contract changes. Record decision status, exact verification, and next work in [STATUS](planning/STATUS.md) and [HANDOFF](planning/HANDOFF.md).
- Follow the [GitHub approval policy](AGENTS.md#approval-boundaries) before changing GitHub. Ask the owner before changing approved architecture, scientific rules, scope or license, using external services, deploying, publishing or making the repository public, or performing destructive operations.
