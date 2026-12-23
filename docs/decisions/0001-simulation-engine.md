# ADR 0001 — Simulation engine

- **Status** Accepted by the owner on 2026-12-02.
- **Context** The core needs explicit deterministic tick ordering, a stable RNG contract and inspectable ledger transactions. CPU-only execution and a small dependency footprint matter.
- **Alternatives** Use Mesa for framework lifecycle and utilities, or build a small custom engine with equally explicit contracts. Consider NumPy for indexed storage and numeric tables if justified.
- **Decision** Start with a custom synchronous Python core. Use NumPy selectively where the data layout warrants it. Keep framework integration at adapters.
- **Consequences** The project owns its scheduler, validation and determinism coverage. A framework can be reconsidered if common abstractions dominate the core or measured bottlenecks warrant a change. No throughput advantage is assumed.

Numerical world rules are tracked in [ADR 0002](0002-world-and-economy.md). See [Architecture](../ARCHITECTURE.md).
