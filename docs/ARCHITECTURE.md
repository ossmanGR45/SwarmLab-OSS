# Architecture

## Constraints and accepted stack

The master plan specifies a local, CPU-first modular monolith with a deterministic headless core and bounded background execution. The owner accepted a custom synchronous Python core with optional NumPy where data layout justifies it, FastAPI/Pydantic, SQLite with filesystem artifacts, and React/TypeScript/Vite with HTML Canvas. See [engine decision](decisions/0001-simulation-engine.md) and [local application architecture](decisions/0005-local-application-architecture.md).

```mermaid
flowchart TD
    Browser[React and Canvas] --> API[REST and WebSocket]
    API --> Manager[Experiment manager]
    CLI[Headless CLI] --> Core[Simulation and policies]
    Manager --> Worker[Bounded background runner]
    Worker --> Core
    Core --> Metrics[Domain events and measurements]
    Metrics --> Worker
    Manager --> Storage[SQLite and artifact store]
    Worker --> Storage
    Storage --> Export[Versioned CSV and JSON]
```

## Ownership and dependencies

| Boundary | Responsibility |
| --- | --- |
| World, economy and events | Own grid resources, environmental effects, balances, legal actions and deterministic tick transitions. |
| Policy interface | Receives observations, masks and transitions through typed values. Owns learning state and policy random streams. |
| Core run driver | Accepts validated configuration, root seed and policies. Yields semantic events and sampled state. Operates headlessly with an in-memory sink. |
| Experiment manager and runner | Admit jobs, track state, enforce caps, supervise work, observe cancellation and reconcile crashes. Map durable outputs to run IDs. |
| Storage and exports | Own SQLite transactions, schema revisions, artifact publication, read cursors and export serialization. |
| REST, streaming and UI | Validate boundary inputs and render durable state. Translate external schemas to application commands and consume core outputs through the manager. |

The domain must import neither FastAPI, SQLite adapters, UI types, nor job scheduling primitives. Use tick-number time inside the domain. Wall-clock cutoffs, stream pacing and profiling belong to infrastructure. Policies have no mutable world reference. Keep transport and storage schemas separate from domain objects.

SL-002 establishes the loopback ASGI entry point `swarmlab.api.app:app` and a separately built React shell. Both start independently. The development entry points and lockfile commands are in [Development](DEVELOPMENT.md).

The ASGI lifespan takes an exclusive OS lock per data directory, reconciles abandoned rows and artifacts, and starts the supervisor. The supervisor claims queued runs in creation order and uses one spawned process for CPU isolation. A private pipe carries one sample at a time. The child waits for the supervisor's commit before starting another tick and exits at its next exchange if it loses the supervisor. The API reads committed SQLite and artifact state, including on WebSocket reconnect. See the [accepted limits](decisions/0005-local-application-architecture.md#sl-015-worker-and-stream-design), [API](API.md) and [Data model](DATA_MODEL.md).
