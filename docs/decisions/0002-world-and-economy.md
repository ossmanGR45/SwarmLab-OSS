# ADR 0002 — World and economy

- **Status** World ruleset v1 accepted for SL-003 through SL-005 on 2026-12-03. Event ruleset v1 accepted for SL-010 on 2026-12-07.
- **Context** Comparable runs require versioned physical rules, transaction units and conflict order. Bounds must support the proposed population range.
- **Alternatives** Exclusive occupancy with population/cell constraints or shared cells with resource contention. Fixed integer prices or endogenous pricing. Aggregate fixed-point or rounded whole-unit regeneration.
- **Decision** The [simulation specification](../SIMULATION_SPEC.md) uses shared cells, whole units, fixed base prices with event modifiers, a single treasury and seeded revalidation of competing actions.
- **Consequences** The model is straightforward to audit. Crowding effects are limited and regeneration multipliers can round a small base rate to zero. Test the authored event effects and use appropriate rates for the intended intervention.

For SL-003, the owner approved v1 grid bounds and coordinates, the reserved market cell, the unsigned 64-bit root seed convention, and food patch placement, stock, capacity and regeneration. The [world implementation contract](../SIMULATION_SPEC.md#sl-003-implementation) records exact bounds and RNG derivation.

For SL-004, the owner approved shared cells, seeded agent spawning and initial state, stable action IDs, movement, rest and wait, post-action metabolism and death, and seeded conflict resolution from a shared pre-action snapshot. The [scheduler implementation contract](../SIMULATION_SPEC.md#sl-004-implementation) specifies the tick stages and economy extension points.

For SL-005, the owner approved integer food and credits, inventory and market capacities, the shared treasury, finite jobs, fixed wages and prices, market access, and accounting for food sources and sinks and death settlement. See the [economy implementation](../SIMULATION_SPEC.md#sl-005-implementation) and [ledger schema](../DATA_MODEL.md#domain-ledger-v1). Later approvals must identify the ruleset version and the accepted scope.

## SL-010 event ruleset v1

The four event types apply at the start of the [tick lifecycle](../SIMULATION_SPEC.md#full-tick-lifecycle).

| Event | Targets and allowed factors |
| --- | --- |
| Resource scarcity | Global patch regeneration, from 0 to 1 inclusive. |
| Resource recovery | Global patch regeneration, from 1 to 4 inclusive. |
| Localized shortage | Patch regeneration within a required rectangle, from 0 to 1 inclusive. |
| Economic crisis | Global buy price, sell price, wage and jobs per tick. Each factor is independently set from 0 to 4 inclusive and defaults to 1. |

Accept at most 32 events per run. Each event has a unique ID of 1–64 ASCII letters, digits, dots, underscores or hyphens. The integer trigger is between tick 0 and the last configured tick. Duration is an integer from 1 through 10,000 ticks. An event is active from its trigger through the tick before `trigger + duration`. The run horizon clips that interval. A localized rectangle uses half-open integer coordinates `0 ≤ x_min < x_max ≤ width` and `0 ≤ y_min < y_max ≤ height`. Reject out-of-bounds rectangles and regions on global events. Factors use exact rational arithmetic with integer numerator 0–1,000 and denominator 1–1,000.

Compute modifiers before regeneration and the market job reset. Multiply all active factors per target, including applicable local factors for each patch. Cap the final product at 4, then apply it to the baseline and round down once. For example, `3/4 × 3/2` leaves a one-unit base regeneration rate at one whole unit. Cap produced food at remaining patch capacity. Wage and sell price have a floor of 1 credit, and buy price has a floor equal to the effective sell price. Jobs and regeneration can be zero. Use the effective market terms throughout the tick for both legality checks and transfers.

When events end, recompute from the baseline and the still-active events. Patch stocks, market balances and past transfers carry forward. Report active event IDs in sorted order on committed ticks. An empty schedule preserves existing seeded behavior. Event timing and effects use no random draws, so paired runs can reuse the same schedule with the same world and scheduler roots. The event ruleset version is separate from the existing world ruleset version.

Verification covers trigger and end ticks, clipping, local boundaries, order-independent overlap, crisis floors, capacity and ledger conservation, restoration, and empty-schedule replay.
