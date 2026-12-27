# Roadmap

SwarmLab is a local laboratory for comparing how agents make decisions in the same simulated economy. Our next priority is to let someone watch a surprising choice, inspect the policy behind it and reproduce the result on a CPU.

## Starting point

The headless engine, baseline policies, tabular Q-learning, local experiment workspace, Village playback, comparisons, exports and packaging have [verification records](planning/STATUS.md). The [original four-week plan](docs/MASTER_PLAN.md) describes their development. [SwarmLab v1.0.0](docs/releases/v1.0.0.md) includes Decision Replay and an offline walkthrough. [SwarmLab v1.1.0](docs/releases/v1.1.0.md) adds local decision recording and synchronized comparisons (SL-036 and SL-037).

In the [held-out experiment](research/EVALUATION_V1.md), training extended survival relative to an untrained table, yet all trained populations died out. In one reconstruction, Agent 6 harvested food and then chose Rest on 19 consecutive decisions when Eat was legal. This is a diagnostic example from one checkpoint. The matched controls had identical survival paths.

## Delivery order

Start with [Decision Replay](planning/BACKLOG.md#sl-034--decision-replay). Later work has separate acceptance checks in the [backlog](planning/BACKLOG.md#decision-replay-and-growth). Use the [handoff](planning/HANDOFF.md#next-task) for the next executable task. Estimates are planning windows for a maintainer, with no publication deadline.

| Priority | Work | Completion signal |
| --- | --- | --- |
| First | SL-034 · Inspect a recorded decision | Open one verified episode offline, switch agents and follow the ranking and outcome at any tick. |
| Launch preparation · first week | SL-035 · Demo and README, then [SL-024](planning/BACKLOG.md#sl-024--release) · Release review | A short captioned walkthrough leads to the trace, source and reproduction. Review package, license, attribution and contacts before authorized publication. |
| Weeks 2–3 | SL-036–037 · Run inspection and synchronized comparison | Capture a bounded opt-in trace, compare matched starts and identify the first different action. |
| Weeks 3–6 | SL-038–040 · Investigate learning failures | Count opportunities, training visits and choices. Test training budget and representation separately on fresh seeds. |
| Months 2–3 | SL-041–042 · Contributor experience | A new contributor can run a Python policy and submit reproducible challenge results. |
| As workloads grow | SL-043–044 · Capacity and batches | Establish current CPU, storage and throughput baselines, then resume independent runs deterministically. |
| Later | SL-045 onward · Richer worlds and intelligence | Verify a binding resource constraint, test storage in isolation and evaluate evolution and cooperation in stages. |

**Launch targets.** Four of five first-time viewers can explain the decision and suggest a test. Two clean installs reproduce the example. In the first public month, aim for three independent reproductions, one outside policy submission and one follow-up experiment. These are targets, not measured results.

## Future scope

Evolutionary policies and diversity metrics remain the planned v2 direction. The [learning roadmap](planning/LEARNING_ROADMAP.md) provides the research context for storage, agent differences, pricing and interoperability. Later work can test communication, reputation, cooperation and advanced multi-agent learning. Keep CPU-only baselines available. Consider adapters, optional local language models and distributed execution only with a demonstrated use case and an approved design. Public hosting and real-world applications require separate review.

The growth sequence does not change release gates, scientific rules or architecture. New mechanisms need accepted decisions before implementation. Public release requires owner approval.
