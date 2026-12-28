# Changelog

## [1.2.0](docs/releases/v1.2.0.md) · 2026-12-28 · Learning Dynamics

- Trace missed food opportunities and compare five training budgets across 20 replicates and 30 fresh evaluation worlds. [Results](research/TRAINING_BUDGET_RESULTS_V1.md) include offline charts and reproducible protocols.
- Train for up to 1,000 episodes in Python within the existing workload limit. Schedules above 50 use checkpoint schema 2. The default stays at 20 and existing checkpoints remain readable.

## [1.1.0](docs/releases/v1.1.0.md) · 2026-12-27 · Decision Intelligence

- Run two policies head-to-head or inspect saved recordings in Compare runs → Decisions. Scrub synchronized Village maps, find the first recorded action difference and inspect execution, rewards and missing evidence.

- Optional recording for selected agents and ticks in Rule-based, Random and frozen Q-learning runs. Inspect decisions in Laboratory or Results and check storage usage in Settings.
- Opening a store upgrades its SQLite schema to v3. [Back up before upgrading](docs/DEPLOYMENT.md#back-up-restore-and-upgrade).

## [1.0.0](docs/releases/v1.0.0.md) · 2026-12-25

This first release brings together a local experiment lab, reproducible training and a held-out study. [Install from source](docs/DEPLOYMENT.md#install-and-start) or test the [local ZIP](docs/DEPLOYMENT.md#install-the-local-zip).

### Changed

- Redesigned Experiments, Laboratory, Results, Compare runs and Settings with shared navigation, clearer controls and responsive layouts.

### Removed

- Retired the guided Learn tab. Its bookmarks open Experiments, and saved study runs remain in experiment history and Compare runs.

### Added

- A local ZIP with a prebuilt browser app, wheel, hashed runtime requirements and third-party browser notices.
- Seeded headless simulation, three policy families, checkpoint training and a 240-episode [evaluation](research/EVALUATION_V1.md).
- Experiment revisions, live inspection and cancellation, recorded playback, paired comparisons and CSV and JSON exports.
- A 39-second captioned walkthrough, downloadable offline replay and an encoder exercise for new contributors.
- Decision Replay reconstructs a frozen study episode with ranked legal choices, rewards, keyboard playback and an offline viewer.
- Local single-origin launcher and offline backup and restore with artifact verification.
- Locked installation instructions and a wheel, sample run and restore smoke on Windows and Ubuntu.
- Repository governance, technical specifications, architecture proposals and the four-week MVP backlog.
- Contribution templates and rules for reproducible experiments, verification and local execution.
