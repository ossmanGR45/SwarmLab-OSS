# Architecture decision records

An ADR records context, alternatives, decision, consequences and status. A proposed ADR describes a recommendation. The owner records acceptance and date before work depends on it. Retain superseded ADRs with a link to the replacement and update affected contracts.

| ADR | Status | Review gate |
| --- | --- | --- |
| [0001 Simulation engine](0001-simulation-engine.md) | Accepted 2026-12-02 | Custom synchronous Python core. |
| [0002 World and economy](0002-world-and-economy.md) | World ruleset v1 accepted on 2026-12-03. Event ruleset v1 accepted on 2026-12-07. | SL-003 through SL-005 and SL-010. |
| [0003 Learning and checkpoints](0003-learning-and-checkpoints.md) | Policy interface and learning v1 accepted on 2026-12-03. Checkpoint and episode contract v1 accepted on 2026-12-05. | SL-007 through SL-009. |
| [0004 Open-source license](0004-open-source-license.md) | Accepted 2026-12-23 | Apache-2.0, copyright 2026 Othman. Publication requires separate authorization. |
| [0005 Local application architecture](0005-local-application-architecture.md) | SL-002 stack accepted 2026-12-02. Storage contract and local REST boundary accepted 2026-12-07. Worker and stream design accepted 2026-12-08. | Profile release capacity in SL-021. |
| [0006 Experiment library](0006-experiment-library.md) | Accepted for SL-025 | Immutable run revisions and library lifecycle. |
| [0007 Seasonal regrowth](0007-seasonal-regrowth.md) | Authorized for SL-028 on 2026-12-14 | World ruleset v2 and first headless study. |
| [0008 Travel energy](0008-travel-energy.md) | Authorized for SL-030 on 2026-12-15 | Versioned movement energy and the travel Learn exercise. |
| [0009 Decision traces](0009-decision-traces.md) | Accepted for SL-036 | Opt-in local recording, retention and budgets. |
| [0010 Decision comparison](0010-decision-comparison.md) | Accepted 2026-12-27 | SL-037 matched pairs, coverage and explanations. |
| [0011 Extended training budgets](0011-extended-training.md) | Accepted 2026-12-28 | SL-039 supports up to 1,000 episodes. The owner approved study revision 2. |

See [status](../../planning/STATUS.md) for further open questions that may warrant additional ADRs.
