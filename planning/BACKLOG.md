# SwarmLab backlog

The original sequence follows the [master plan](../docs/MASTER_PLAN.md). For current work see [Decision Replay and growth](#decision-replay-and-growth) and the [roadmap](../ROADMAP.md). Finish dependency acceptance and required owner decisions before starting dependent work. Track actual dates, approvals and evidence in [STATUS](STATUS.md) and [HANDOFF](HANDOFF.md).

| Gate | Tasks | Evidence required to advance |
| --- | --- | --- |
| Week 1 · headless society | SL-001–SL-006 | A seeded CLI run reproduces simulation state and ledger results, and both baseline policies act legally. |
| Week 2 · learning and measurement | SL-007–SL-012 | Q updates and checkpoint round trips pass, evaluation freezes policies, and pilot runs produce actual metrics and profiling records. |
| Week 3 · experiment lifecycle | SL-013–SL-019 | A local browser can configure, run, inspect, cancel, export and compare persisted experiments using real run data. |
| Week 4 · verified MVP | SL-020–SL-024 | Held-out results, resource and safety checks, user-flow tests, clean install and release review have recorded evidence. Publishing requires owner authorization. |

The first 24 items cover the original release gates. Additional items are separately scoped improvements. Prioritize research correctness, deterministic tests and safe execution throughout.

## Week 1 · Reproducible headless world

### SL-001 — Repository governance

- **Objective** Establish a usable repository and reviewable implementation baseline.
- **Dependencies** None.
- **Scope** Local Git, source plan copy, agent and contribution policy, technical specifications, ADRs, backlog and handoff.
- **Out of scope** Application code, executable CI, license adoption and remote publication.
- **Implementation requirements** Preserve the source plan and existing files. Verify Codex discovery in official documentation. Record proposed architecture and operating rules.
- **Acceptance criteria** Required files exist, all 24 tasks have the specified fields, four gates are defined, references resolve and approval state is explicit.
- **Testing** Verify plan hash, relative Markdown links, task dependency order and cycles, configuration and repository state. Record independent review.
- **Documentation** Maintain [status](STATUS.md), [handoff](HANDOFF.md) and [ADR index](../docs/decisions/README.md).

### SL-002 — Initialize backend, frontend and CI

- **Objective** Make clean installs and core quality commands repeatable.
- **Dependencies** SL-001.
- **Scope** Python and TypeScript scaffolds, lockfiles, linting, type checks, smoke tests, builds and CI.
- **Out of scope** Simulation behavior, persistence, runnable experiment UI and deployment.
- **Implementation requirements** Obtain owner approval to start and accept stack direction. Select stable compatible runtimes and tools. Separate frontend and backend entry points, minimize dependencies and set least-privilege CI.
- **Acceptance criteria** A clean checkout installs with locked versions. Both smoke suites, lint, types and builds pass through documented commands and configured CI.
- **Testing** Run clean install, CI-equivalent commands and Windows smoke verification. Record hosted CI availability separately.
- **Documentation** Update [Development](../docs/DEVELOPMENT.md), [Testing](../docs/TESTING.md), [Architecture](../docs/ARCHITECTURE.md) and stack ADRs.

### SL-003 — Seeded world and resources

- **Objective** Implement deterministic grid initialization and renewable food.
- **Dependencies** SL-002.
- **Scope** World config, grid coordinates, patches, bounds and regeneration.
- **Out of scope** Agent actions, market trading and shock application.
- **Implementation requirements** Accept the relevant world ADR quantities. Validate dimensions, define versioned RNG derivation and initialize stable patch locations and capacities.
- **Acceptance criteria** The same seed/config reproduces patch and resource state within the supported environment. Regeneration saturates at capacity and never produces stock in non-patch cells.
- **Testing** Seeded fixtures, different-seed coverage, bounds and regeneration property tests.
- **Documentation** Update [Simulation specification](../docs/SIMULATION_SPEC.md) with actual initialization, RNG version and validation.

### SL-004 — Agent state, actions and scheduler

- **Objective** Make agent state and conflicts resolve reproducibly.
- **Dependencies** SL-003.
- **Scope** Agent state, snapshots, eleven-action identifiers, movement/rest/wait, scheduler, metabolism and death hook.
- **Out of scope** Full economy actions, training and environmental shocks.
- **Implementation requirements** Preserve stable identifiers, apply legal masks, enforce bounded moves and seeded resolution. Route economy decisions through explicit extension points until SL-005 supplies them.
- **Acceptance criteria** Dead agents cannot act. Equal seeds resolve intentions in equal order. Conflict results are explicit and no position leaves the grid.
- **Testing** Boundary, age, death, deterministic scheduler and contested-effect fixtures with a controlled shared resource.
- **Documentation** Update [Simulation specification](../docs/SIMULATION_SPEC.md) and test coverage map.

### SL-005 — Economy, food and ledger

- **Objective** Add harvesting, consumption, employment and trading with auditable accounting.
- **Dependencies** SL-004.
- **Scope** Inventory and market caps, wages, prices, trade range, treasury, food sources/sinks and death transfers.
- **Out of scope** Banking, dynamic pricing, taxation and companies.
- **Implementation requirements** Implement exact accepted integer rules. Revalidate shared resources during resolution and record balanced ledger entries.
- **Acceptance criteria** Stocks and balances remain nonnegative. Food and currency reconcile from initialization through all actions and death. A contested invalidated action records a wait.
- **Testing** Known transfers, conservation properties, out-of-stock and insufficient-funds cases, boundary capacity, and single treasury payout contention.
- **Documentation** Version final numerical rules in [Simulation specification](../docs/SIMULATION_SPEC.md) and ledger fields in [Data model](../docs/DATA_MODEL.md).

### SL-006 — Baselines and headless CLI

- **Objective** Run reproducible artificial societies using random and fixed-heuristic agents.
- **Dependencies** SL-005.
- **Scope** Two baseline strategies, a minimal common policy boundary, seeded config and a headless CLI.
- **Out of scope** Full policy serialization contract, Q-learning, training and web service.
- **Implementation requirements** Use immutable decision inputs, legal actions and policy-specific seeds. Provide reproducible scenario input and deterministic outputs suitable for a regression fixture.
- **Acceptance criteria** Both policies complete a seeded headless run using legal actions. Repeated same-seed commands match semantic state, ledger and baseline measurements.
- **Testing** CLI smoke, known heuristic decisions, legality, repeated seeded runs and stream independence.
- **Documentation** Add working commands and artifacts to [Development](../docs/DEVELOPMENT.md) and baseline policy behavior to [AI design](../docs/AI_DESIGN.md).

## Week 2 · Learning and experimental measurement

### SL-007 — Policy architecture

- **Objective** Finalize interchangeable typed policy and transition contracts.
- **Dependencies** SL-006.
- **Scope** Observation and action types, masks, transition lifecycle and minimal policy state hooks.
- **Out of scope** Q update math, checkpoint files and training driver.
- **Implementation requirements** Accept policy interface decisions. Migrate both baselines, keep full observations immutable and separate policy state from physical state.
- **Acceptance criteria** A test policy and the two baselines can be swapped without core changes. Invalid actions fail clearly and next observations match decision timing.
- **Testing** Contract, immutable input, masked choice, conflict outcome and terminal-transition tests.
- **Documentation** Update [AI design](../docs/AI_DESIGN.md) and affected world transition rules.

### SL-008 — Tabular Q-learning

- **Objective** Implement mathematically verifiable masked Q-learning.
- **Dependencies** SL-007.
- **Scope** Versioned encoding and reward, independent tables, seeded exploration, tie-breaking and terminal updates.
- **Out of scope** Checkpoint persistence, driver loops and optimization claims.
- **Implementation requirements** Accept table layout and rewards, track component rewards and specify discount, learning rate and epsilon config validation.
- **Acceptance criteria** Known Q updates match calculated values. Next-state bootstrapping masks illegal actions and terminal updates omit bootstrap.
- **Testing** Numeric hand calculations, encoding boundaries, epsilon behavior, ties and reward component fixtures.
- **Documentation** Document versions, equations and limitations in [AI design](../docs/AI_DESIGN.md).

### SL-009 — Training and checkpoints

- **Objective** Train across seeded episodes, save state and evaluate frozen policies.
- **Dependencies** SL-008.
- **Scope** Episode runner, seed manifest, checkpoint round trip, compatibility validation and frozen evaluation.
- **Out of scope** Guaranteed convergence, shared Q-table research and public checkpoint hosting.
- **Implementation requirements** Accept the data-only checkpoint schema. Reset worlds and per-episode RNG while retaining accepted learned state. Serialize provenance and enforce bounds.
- **Acceptance criteria** A compatible checkpoint yields the same frozen actions after reload. Evaluation leaves table bytes unchanged and distinguishes adaptation. Invalid or oversized checkpoints fail safely.
- **Testing** Round trip, version and shape rejection, schedule endpoint, baseline seed separation and frozen evaluation tests.
- **Documentation** Update [AI design](../docs/AI_DESIGN.md), [Data model](../docs/DATA_MODEL.md), and the checkpoint ADR.

### SL-010 — Environmental shocks

- **Objective** Apply reproducible scarcity, crisis, localized shortage and recovery events.
- **Dependencies** SL-005.
- **Scope** Event types, schedule and region validation, modifier composition and baseline restoration.
- **Out of scope** Climate cycles, random external events without seeds and complex markets.
- **Implementation requirements** Accept event arithmetic, caps and boundaries. Evaluate modifiers before regeneration and use exact proposed overlap semantics once approved.
- **Acceptance criteria** Events activate and end on specified ticks. Overlap and region behavior match fixtures. Ending events restores unaffected baseline behavior.
- **Testing** Start/end, overlap, crisis floors, clipping, local regions and deterministic schedules.
- **Documentation** Record event fields, bounds and examples in [Simulation specification](../docs/SIMULATION_SPEC.md).

### SL-011 — Metrics and samples

- **Objective** Produce interpretable measurements with explicit denominators.
- **Dependencies** SL-009, SL-010.
- **Scope** Survival, wealth, energy, trade, efficiency, reward, recovery and snapshot sampling.
- **Out of scope** Statistical claims, web charts and long-term artifact persistence.
- **Implementation requirements** Accept formulas and undefined-value conventions before data collection. Record coverage, baseline windows, living counts and provenance links.
- **Acceptance criteria** Metrics match hand-computed fixtures and preserve undefined values. Report actual sample coverage and terminal state.
- **Testing** Extinction, zero-wealth Gini, even median, missing baseline and recovery threshold, zero denominator and tick sampling.
- **Documentation** Version formulas in [Experiment protocol](../docs/EXPERIMENT_PROTOCOL.md) and fields in [Data model](../docs/DATA_MODEL.md).

### SL-012 — Pilot experiments and profiling

- **Objective** Establish measured pilot baselines and validate the evaluation workflow.
- **Dependencies** SL-011.
- **Scope** Small paired pilot scenarios, frozen learned performance, baseline comparisons and initial profiling.
- **Out of scope** Final held-out claims and tuning against the final test seeds.
- **Implementation requirements** Use development-only seeds, retain raw outputs and hardware details, and run bounded reference and stress configurations.
- **Acceptance criteria** Reproduction commands link to actual pilot results and runtime/peak RAM evidence. Report failures, uncertainty and incomplete performance coverage.
- **Testing** Re-run one seed/config, verify manifest and denominators, and reconcile a pilot statistic against raw data.
- **Documentation** Add a research pilot report and update [Performance](../docs/PERFORMANCE.md) with measured versus proposed values.

## Week 3 · Local experimental laboratory

### SL-013 — Persistence and artifacts

- **Objective** Store validated experiment and run state with durable recoverable artifacts.
- **Dependencies** SL-011.
- **Scope** SQLite schema/migration, experiment/run repositories, committed metrics and snapshots, checkpoint references and integrity metadata.
- **Out of scope** Public data service and background worker supervision.
- **Implementation requirements** Choose and version schemas and codecs, bound artifact sizes, keep managed relative paths and publish atomically before committing references. Persist opaque checkpoint IDs and compatibility metadata for selection.
- **Acceptance criteria** Round trips preserve provenance and metrics. Readers see published records only. Interrupted writes and invalid references surface safely and allow reconciliation.
- **Testing** Temporary-database migration, Unicode config round trip, atomic visibility, missing artifact and orphan reconciliation.
- **Documentation** Update [Data model](../docs/DATA_MODEL.md) with migrations, format and recovery procedures.

### SL-014 — REST API

- **Objective** Expose validated experiment and run resources with stable responses.
- **Dependencies** SL-013.
- **Scope** Create/list/read experiments, start queued run, status and persisted metric/snapshot reads. Specify comparison and export routes for SL-018/019.
- **Out of scope** Background execution, WebSocket, and full export/comparison processing.
- **Implementation requirements** Implement versioned Pydantic contracts, error envelope, bounded pagination and local origin checks. Map requests to manager commands. Choose and document how the builder obtains opaque checkpoint IDs and validate their compatibility on run start.
- **Acceptance criteria** Valid requests create records and retrieve consistent versions. Invalid inputs and cursors return documented errors. A run start persists a queued record without doing simulation work in the request. The documented checkpoint workflow supplies a valid reference and rejects an incompatible one.
- **Testing** FastAPI integration for valid/invalid inputs, pagination boundaries, unknown IDs and loopback/Host/origin policy.
- **Documentation** Update [API](../docs/API.md) and publish the implemented OpenAPI contract in-repo.

### SL-015 — Background execution and live stream

- **Objective** Complete, cancel or fail bounded background runs and expose durable progress.
- **Dependencies** SL-014.
- **Scope** Admission, runner, cancellation route, restart reconciliation, WebSocket reconnect and backpressure.
- **Out of scope** Distributed workers, persistent replay delivery and public access.
- **Implementation requirements** Confirm worker mechanism and interim limits. Persist status before broadcast, coalesce progress and define handling of completion/cancellation races.
- **Acceptance criteria** Over-limit jobs receive documented feedback. Cancellation reaches one terminal state. Restart and reconnection show committed partial state with safe resumable viewing.
- **Testing** CPU job integration, saturation, queued/active cancellation, worker crash, restart and slow-subscriber cases.
- **Documentation** Update [Architecture](../docs/ARCHITECTURE.md), [API](../docs/API.md), [Threat model](../docs/THREAT_MODEL.md) and limit assumptions.

### SL-016 — Experiment library and builder

- **Objective** Let an operator configure and submit a versioned experiment through the local UI.
- **Dependencies** SL-014.
- **Scope** Experiment library, form, configuration review and policy/checkpoint controls.
- **Out of scope** Live Canvas, result charts and comparison.
- **Implementation requirements** Validate size, ticks, population and events with server-authoritative errors. Preserve seed precision, show API errors and support keyboard form navigation. Use the documented workflow for selecting a compatible checkpoint by opaque ID.
- **Acceptance criteria** Valid config round-trips through the API. Invalid field and relationship errors are visible and routed to their fields. Empty and loading states are distinguishable. A selected compatible checkpoint reaches the run-start request and a rejected reference is explained.
- **Testing** Form, seed round trip, server rejection, event fields and create/list integration.
- **Documentation** Record builder usage, supported fields and local frontend workflow in [Development](../docs/DEVELOPMENT.md) and [Product](../docs/PRODUCT.md).

### SL-017 — Live laboratory and inspector

- **Objective** Observe and cancel actual local runs through the laboratory.
- **Dependencies** SL-015, SL-016.
- **Scope** Canvas grid, resources, agents, market, status, reconnect and accessible inspector.
- **Out of scope** Replay timeline, 3D and fine-grained UI polish.
- **Implementation requirements** Render sampled snapshots with bounded updates. Provide non-color policy cues, textual state and progress/error/cancel affordances.
- **Acceptance criteria** The UI displays persisted real data, recovers latest state after reconnect and reports applied cancellation. Keyboard users can inspect a selected agent.
- **Testing** Canvas coordinate and render fixtures, inspector state and live/terminal/reconnect/cancel browser flow.
- **Documentation** Document navigation, sampling limits and failure states in [Product](../docs/PRODUCT.md) and the operator guide.

### SL-018 — Results and exports

- **Objective** Show measured outcomes and export traceable research data.
- **Dependencies** SL-015, SL-017.
- **Scope** Result charts, coverage, undefined values and CSV/JSON export.
- **Out of scope** Multi-run statistical aggregation and replay.
- **Implementation requirements** Use durable values from the API and include schema/config/provenance in exports. Enforce size bounds and safe CSV serialization.
- **Acceptance criteria** Chart values match stored measurements. Exports reproduce the displayed run identity and coverage and label partial states and missing values.
- **Testing** Round-trip CSV/JSON fixture, numeric values and undefined cases, partial export and size ceilings.
- **Documentation** Update [API](../docs/API.md), [Data model](../docs/DATA_MODEL.md) and user-facing export instructions.

### SL-019 — Comparison and optional replay

- **Objective** Compare compatible run outcomes with honest coverage and uncertainty.
- **Dependencies** SL-018.
- **Scope** Comparison API and UI, alignment, pairing, compatibility feedback and optional sampled replay after required work.
- **Out of scope** Reconstruction of unsampled state and inference about real-world populations.
- **Implementation requirements** Define shared dimensions and coverage rules. Warn on incompatible rulesets or unmatched seeds, and report descriptive results without inferential claims when pairing is unavailable.
- **Acceptance criteria** Users can compare compatible measured runs, inspect coverage, and identify why a pairing is unavailable. Any replay preserves sample positions and gaps.
- **Testing** Alignment fixtures, mixed-version rejection, partial pair coverage and browser compare flow.
- **Documentation** Record comparison semantics in [API](../docs/API.md), [Experiment protocol](../docs/EXPERIMENT_PROTOCOL.md), and user docs.

## Week 4 · Research, verification and release

### SL-020 — Final held-out evaluation

- **Objective** Publish a reproducible account of measured outcomes from matched independent test seeds.
- **Dependencies** SL-012, SL-019.
- **Scope** Prespecified experiments, raw artifacts, seed manifests and research report.
- **Out of scope** Claims of superiority without evidence and changes tuned on held-out seeds.
- **Implementation requirements** Freeze checkpoint/configuration choices, use at least 10 paired held-out seeds per condition (30 if feasible), and record effects, uncertainty, missing pairs and negative results.
- **Acceptance criteria** Readers can trace reported results to matched raw runs and reproduce a sample. The report states assumptions, failure handling and synthetic model limits.
- **Testing** Re-run a sampled seed and recompute reported effects and intervals from artifacts. Verify train/tune/test seed disjointness.
- **Documentation** Add the measured research report, scenarios and manifests. Record deviations from [Experiment protocol](../docs/EXPERIMENT_PROTOCOL.md).

### SL-021 — Performance and security

- **Objective** Derive verified safe operating limits and address measured bottlenecks.
- **Dependencies** SL-012, SL-019.
- **Scope** Hardware profiling, resource budgets, local compute/storage settings, local boundary checks and artifact integrity.
- **Out of scope** Hosted service hardening, GPU features and unmeasured optimization.
- **Implementation requirements** Measure reference and bounded stress runs, record hardware and variance, enforce queue/time/stream/storage caps, and verify trusted local boundaries. Expose effective compute and storage caps in settings and document which limits can be edited, where, and within what bounds.
- **Acceptance criteria** Benchmarks report execution conditions and failures. Limits reject excessive input, preserve consistency and show documented operator errors. Settings show the enforced limits. Deviations from targets are recorded.
- **Testing** Measure actual time/RAM/throughput. Test admission, origin restrictions, safe filesystem access, invalid checkpoints, output sizes and interrupted jobs.
- **Documentation** Update [Performance](../docs/PERFORMANCE.md), [Threat model](../docs/THREAT_MODEL.md) and limits/operational instructions.

### SL-022 — Full verification

- **Objective** Verify the MVP through normal entry points and prevent regressions.
- **Dependencies** SL-020, SL-021.
- **Scope** Backend, frontend, integration, browser, reproducibility, safety and benchmark smoke checks.
- **Out of scope** Packaging and public deployment.
- **Implementation requirements** Run an end-to-end local create/start/inspect/reconnect/cancel/compare/export workflow using real seeded data and extend CI to cover the stable slice.
- **Acceptance criteria** Acceptance and CI evidence is linked to the candidate revision. Required checks pass or the task remains blocked with evidence.
- **Testing** Execute configured CI-equivalent commands, independent regression suite, browser flow and bounded smoke benchmark.
- **Documentation** Record exact results, environments and identified limitations in [Testing](../docs/TESTING.md), status and handoff.

### SL-023 — Packaging and documentation

- **Objective** Make the candidate reproducibly installable and usable by a new local operator.
- **Dependencies** SL-022.
- **Scope** Clean install, supported platform matrix, backup/upgrade instructions, sample scenarios, research and user docs. Docker Compose is optional.
- **Out of scope** Hosted installation and public publication.
- **Implementation requirements** Verify tool locks, license attribution inputs, startup/shutdown and data retention. Document commands for a clean machine or comparable isolated environment.
- **Acceptance criteria** A clean install launches the lab and reproduces a sample. Documented backup/restore preserves run outputs. Optional packaging has evidence if included.
- **Testing** Clean install and startup, restore run and artifact integrity, package smoke and cross-check command documentation.
- **Documentation** Update [Readme](../README.md), [Deployment](../docs/DEPLOYMENT.md), [Development](../docs/DEVELOPMENT.md) and research instructions.

### SL-024 — Release

- **Objective** Present a verified MVP and publish only after owner release authorization.
- **Dependencies** SL-023.
- **Scope** Acceptance and independent release review, versioned release notes, demo and approved publication.
- **Out of scope** Public runtime hosting, unrelated features and unapproved publication.
- **Implementation requirements** Confirm license/copyright approval, reporting contacts, runnable packages, links to research evidence and owner sign-off. Prepare the public repository and release artifacts only within granted permissions.
- **Acceptance criteria** Release evidence maps to the master plan and all gates, and the owner approves the release. Authorized publication is verified against the approved revision and version.
- **Testing** Clean-machine install/run demonstration, demo and artifact link checks, required CI and version verification.
- **Documentation** Record release notes, limitations, license, contacts, known issues and final handoff.

## Owner-requested Village renderer

This first Village work item builds on SL-017. Add an accessible Village/Grid choice to the Run Laboratory, original pixel terrain and market art, ID-based characters and decorative cottages outside the playable area. Both renderers must agree on snapshot coordinates, stock, inspection and crowded-cell selection. Verify with an existing run, frontend checks and independent review. [Verification](STATUS.md#village-renderer-verification)

## Owner-requested recorded playback

Village work item 2 builds on the reviewed Village renderer and the existing paginated snapshot endpoint. Pause and step independently of live progress, play recorded samples at a chosen speed, and return to the latest frame. Confirm shared canvas and inspector state across page boundaries and on a reopened completed run.

## Owner-requested recorded action animation

Village work item 3 builds on recorded playback. Render executed movement, harvest, eat, rest, work, buy, sell and wait actions. Interpolate only a confirmed single-cell walk on consecutive ticks. Label tick jumps, support static reduced-motion poses and continue rendering older samples without action records.

## Owner-requested watchable Village example

Village work item 4 adds an opt-in example to the experiment builder, using a fixed seed and existing rule-based policy. Record every tick of a 100-tick run and verify harvest, eat and rest in the inspector. Exercise crowded cells and a large supported recording, compare seeded outcomes across views, and report canvas paint time and playback memory.

### SL-025 — Experiment and Laboratory workflow

- **Scope** Edit, delete and archive experiments, launch from the Laboratory, choose existing policies per run, explain events, and improve navigation and accessibility.
- **Acceptance** Past runs retain their exact revisions, archive keeps history accessible, paired baseline runs retain their effective policy, and the full workflow works by keyboard.
- **Verification** Test SQLite migration, REST lifecycle and admission, browser navigation and paired real runs.
- **Follow-up** Village preview upgrades have their own later milestone.

### SL-026 — Guided baseline evaluation lesson

- **Scope** Add Learn navigation and a Rule-based vs Random lesson using the local experiment, run and comparison APIs. Plan subsequent learning and simulation upgrades.
- **Dependencies** SL-019 comparison and SL-025 experiment and Laboratory workflow are merged on main.
- **Acceptance** A prediction leads to two durable baseline runs with matched initial conditions. Show measured survival, explain the one-seed limit, and link to both recorded runs and the prefilled comparison. Preserve the Village preview.
- **Verification** Keyboard and responsive browser checks, real-run provenance and metric checks, reload, admission recovery and independent review.
- **Follow-up** Use the [learning roadmap](LEARNING_ROADMAP.md) to scope one increment at a time.

### SL-027 — Controlled resource scarcity lesson

- **Scope** Add a second Learn lesson with a control and a scheduled global scarcity intervention. Keep policy and initial conditions matched.
- **Dependencies** SL-010 events, SL-018 measurements, SL-020 held-out report, and SL-026 guided lessons are merged. Use event ruleset v1 as approved.
- **Acceptance** Launch two durable runs. Explain the shock window, report food regenerated over the complete window and horizon survival from the recordings, and show what a one-seed comparison can establish. Preserve links to the existing Laboratory and Results.
- **Verification** Check matched initial snapshots and normalized settings, the intended event window, UI totals against raw tick measurements, reload, independent review and existing lesson regressions.

### SL-028 — Seasonal food regrowth and paired mechanism study

- **Scope** Add opt-in headless world ruleset v2 for constant or seasonal regional regrowth. Use an ODD description and a prespecified controlled study.
- **Dependencies** The v1 world, scheduler, economy, metrics and evaluation are merged. The owner authorized building v2 on 2026-12-14.
- **Acceptance** Preserve v1 deterministic output and storage contracts. Verify seasonal boundaries, exact sub-unit carry, zero rates, event overlap, cap, rollback and ledger conservation. On matching roots, record food availability, travel, and low-energy missed-meal rates before interpreting survival.
- **Follow-up** Expose the verified headless study in Learn through a versioned experiment API and results contract. Continue with travel cost and storage as separate controlled upgrades. The existing Village renderer remains available for v1.

### SL-029 — Seasonal regrowth in Learn

- **Scope** Run and inspect real constant and seasonal world-ruleset-v2 pairs from Learn. Show the recorded mechanism measures before revealing survival.
- **Dependencies** The controlled scarcity lesson and headless v2 seasonal model are merged. The owner authorized app integration on 2026-12-14.
- **Acceptance** Persist the baseline arm configs and v2 evidence, retain the v1 wire and storage shapes, show reloadable results for a selectable shared seed, and open both in the existing Laboratory and Village preview.
- **Verification** Compare initial snapshots and evidence with real worker exports, check stage disclosure and read-only playback, verify v1 API and research reproduction, and obtain independent review.
- **Follow-up** Add movement energy costs before food storage.

### SL-030 — Travel energy costs

- **Scope** Allow versioned per-step movement costs and offer a real paired Learn exercise. Keep the existing Village preview.
- **Dependencies** SL-029 merged through PR #28. Travel-cost implementation authorized on 2026-12-15.
- **Acceptance** V3 validates and persists costs, masks unaffordable moves, charges actual moves, and records two matched runs in Learn. Evidence shows executed moves and energy spent before survival.
- **Verification** Energy and action-mask regressions, existing v1/v2 tests, real paired exports and Village playback, and independent review.
- **Follow-up** Food storage as a separate controlled intervention.

### SL-031 — Learn visual refresh

- **Scope** Replace the promotional Learn banner with a compact lesson heading and readable run settings, and apply a neutral palette with blue controls in Learn.
- **Dependencies** Builds on SL-030 so all four lessons share the layout.
- **Acceptance** Keep each lesson’s real settings, controls, recorded results and links usable from 320 to 1440 pixels. Preserve keyboard focus, high contrast, and the existing Village preview.

### SL-032 — Named comparison run picker

- **Scope** Choose saved runs by experiment name from Compare. Preserve reference and candidate groups and prefilled links.
- **Acceptance** Browse and search current, archived, and historical runs. Show policy, seed, status, and run number. Prevent reuse of a run within or across groups. Preserve the existing result calculation.
- **Verification** Catalog pagination, search and archived history; real-browser picks and cross-group exclusion; existing Results and Learn entry points; component tests and independent review.

### SL-033 — Research workspace redesign

- **Scope** Remove the Learn interface and apply a shared design to the experiment library, builder, live laboratory, results, comparison and settings.
- **Dependencies** Owner request on 2026-12-15. Base on the saved-run picker from SL-032.
- **Acceptance** Old Learn URLs open Experiments. Existing run and experiment links, Village playback, comparison, exports and high contrast remain usable. The workspace fits desktop and narrow viewports.
- **Verification** Frontend checks, real browser workflow, keyboard and responsive checks, and independent review.

## Decision Replay and growth

The owner requested this sequence on 2026-12-23. Implement one item per change. After SL-035, revisit SL-024 before advancing the product sequence. Pending publication decisions do not prevent independent local work. Retain the original SL-020 study and v1 replay paths. Obtain owner acceptance of new architectural or scientific decisions before implementing them.

### SL-034 — Decision Replay

- **Dependencies** SL-008–009, SL-017, SL-020, Village playback and SL-033. The owner requested this first implementation.
- **Scope** Reconstruct one frozen scarcity episode from the committed checkpoint and seed `11557885522336586308`. Provide an in-app viewer and a self-contained offline build. Include every acting agent, Village and Grid, a keyboard timeline and shortcuts to Agent 6 at ticks 33, 34 and 52.
- **Acceptance** Show pre-action observations, legal choices and Q-values, intended and executed action, conflicts, reward components and committed changes. Identify death and subsequent absence of decisions. Preserve the exact seed, versions and digests. Match SL-020 initial and final state, action sequence and every survival count. Leave learning, server limits, stored snapshots and exports unchanged.
- **Verification** Reconstruct in CI and compare with the bundled fixture. Test browser navigation, keyboard steps, last decision, offline use, narrow layouts and the existing laboratory. Record limitations and independent review. No user-supplied trace loading or public hosting.

### SL-035 — Launch walkthrough and first contribution

- **Dependencies** SL-034 verified. Prepare local materials for SL-024. No publication in this task.
- **Scope** Produce a 30–40 second captioned demo. Open on Agent 6 at tick 52, rewind to the harvest, explain row 35, show the paired study and end on the encoder and reproduction instructions. Reorder the README around watching, reproducing and testing one change. Add a short human contributor path and links to open questions.
- **Acceptance** Distinguish the 10 × 11 study from the 12 × 12 Village preset. Describe the null control contrast, one-checkpoint limitation and zero primary effect. Check claims against data. Verify links, offline viewing, captions and fresh installs. Record viewer feedback separately from the four-of-five comprehension target. Hand off release notes, reporting contacts and owner decisions to SL-024.

### SL-036 — Optional decision traces for local runs

- **Dependencies** SL-034 and an approved versioned trace, retention and resource-budget design.
- **Scope** Opt in at run setup. Support a bounded selection of agents and ticks. Capture actual decision inputs, heuristic rule or frozen values, legal mask, resolution and reward. Explain unavailable evidence for historical runs and unsupported modes.
- **Acceptance** Verify trace-on/off state, action and reward parity, restart, cancellation, size enforcement, keyboard access and old recordings. Profile overhead. Preserve existing export versions and exclude machine-specific paths.

### SL-037 — Synchronized decision comparison

- **Dependencies** SL-036 and SL-019.
- **Scope** Link two matched recordings to one tick and agent selector. Identify the first observed action difference and explain later divergence. Keep scenario differences, sampling gaps and terminal states visible. Include the [approved head-to-head launcher and comparison workspace](../docs/decisions/0010-decision-comparison.md).
- **Acceptance** Test identical runs, divergent policies, different starting conditions, missing frames, early extinction and keyboard navigation. Claim a first divergence only with complete preceding coverage.

### SL-038 — Audit missed food opportunities

- **Dependencies** SL-020 and SL-034. Prespecify diagnostics before collecting new evidence.
- **Scope** On development seeds measure visits and training updates per state-action, legal harvest and eating opportunities, choices, execution conflicts and meals. Explain how a zero table value can have different histories. Retain the original 30 seeds for historical comparison.
- **Acceptance** Reconcile action counts to the ledger, demonstrate that observation leaves outcomes unchanged and report undefined ratios explicitly. Separate the selected Agent 6 case from population summaries.

### SL-039 — Training budget experiment

- **Dependencies** SL-038 and an approved study protocol.
- **Scope** Compare the original budget with a longer schedule, holding representation and rewards fixed. Freeze multiple training replicates and use paired fresh evaluation roots, separate from development and tuning.
- **Acceptance** Report horizon survival first, then time-averaged survival, opportunity rates, costs, missing pairs and uncertainty across training and evaluation. Retain negative results and checkpoint manifests.

### SL-040 — Observation encoding experiment

- **Dependencies** SL-038, SL-039 and accepted encoding and checkpoint compatibility decisions.
- **Scope** Test food on the current cell versus pooled nearby food. Evaluate a low-energy split separately. Keep training budget, world and reward fixed within each contrast.
- **Acceptance** Version and test encoders, state counts, memory, checkpoint rejection and v1 playback. Publish paired effects and limitations using fresh prespecified seeds.

### SL-041 — First community policy

- **Dependencies** SL-007 and SL-035.
- **Scope** Provide a standalone Python example changing one baseline priority. Include a small paired headless command, expected illustrative output and a keyboard-readable explanation of the results.
- **Acceptance** Verify clean setup, determinism, legal actions and two matched seeds without editing the API, database or frontend. Document how to submit a test and a policy.

### SL-042 — Reproducible policy challenge

- **Dependencies** SL-041, SL-037 and an approved evaluation protocol. External submissions require the approved release.
- **Scope** Define a fixed challenge scenario, separate development and evaluation roots, resource limits, result manifest and a comparison gallery. Accept data-only results for review. Keep untrusted code out of the service.
- **Acceptance** Validate one reference submission and reject mismatched versions, incomplete evidence and duplicate seeds. Reproduce results independently before presenting comparisons.

### SL-043 — Current capacity baseline

- **Dependencies** SL-021 and SL-036.
- **Scope** Benchmark 100 and 500 agents with equal snapshot cadence, then vary cadence independently. Measure CPU time, elapsed time, peak memory, bytes retained, commit time and playback latency.
- **Acceptance** Record hardware, builds, repetitions and distributions. Check trajectory parity. Identify the measured bottleneck before proposing any larger limit.

### SL-044 — Resumable headless batches

- **Dependencies** SL-043 and an accepted execution design.
- **Scope** Execute an immutable manifest with isolated per-case outputs, interruption recovery and stable aggregation. Consider bounded local parallelism only after measuring the serial runner.
- **Acceptance** Verify resume, duplicate prevention, corrupt or mismatched artifacts, failures and deterministic results across execution orders. Preserve the local service worker cap.

### SL-045 — Resource pressure and finite storage

- **Dependencies** SL-030, [learning roadmap](LEARNING_ROADMAP.md) step 4 and owner approval of scientific changes.
- **Scope** First establish a development scenario with measured constraints on food access. Prespecify a storage intervention against an otherwise matched baseline. Leave pricing and agent heterogeneity to separate studies.
- **Acceptance** Verify physical conservation, exposure, stock and meal traces before interpreting survival. Preserve historical rulesets. Scope evolution, diversity and cooperation separately after this evidence review.
