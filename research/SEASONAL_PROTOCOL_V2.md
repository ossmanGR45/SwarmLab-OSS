# SL-028 paired seasonal regrowth protocol

Freeze this protocol before running the study. The comparison asks whether seasonal regional regrowth changes the food agents encounter and their behavior under the Rule-based policy. It uses [world ruleset v2](../docs/decisions/0007-seasonal-regrowth.md) in both arms.

## Design

Run 30 paired roots on a 12 × 12 grid with 20 agents, 100 initial energy, a 100 energy cap, 50 initial credits and 200 ticks. Schedule no external event. The reference uses constant regrowth and the treatment uses the west/east seasons. Both arms start from identical state digests and use the same scheduler and policy. Each root is an independent analysis unit. For each index 01 through 30, use the unsigned big-endian integer represented by the first eight SHA-256 bytes of `SwarmLab/SL-028/seasonal-v2/evaluation/{index}`. Reserve seed 42 for engineering checks and keep it out of the comparison.

## Read the mechanism first

- **Treatment execution** Compare food regenerated and the time mean of total pre-decision patch stock in each region. Inspect per-tick stock through season transitions. Actual production may differ between arms even with the same nominal rate over a full cycle because stocks have a cap and agents deplete patches.
- **Primary exposure** Share of observed living-agent decisions with food in the current cell or any in-bounds cardinal neighbor. This is local observed patch stock. Inventory and the market may still supply food, and a stocked neighbor may require a move.
- **Travel** Count executed one-cell moves and divide by observed decisions. Report moves per 100 living-agent decisions.
- **Missed-meal proxy** Among agent decisions at energy 50 or below before action, measure the share that execute an action other than Eat. The threshold comes from the fixed heuristic. This includes ticks spent acquiring food and is a low-energy exposure proxy rather than an explicit meal schedule.
- **Survival** Report the share alive after the fixed horizon only after summarizing exposure, travel and missed meals. Completed extinction gives zero horizon survivors. Raw metrics end at the last observed tick.

Compute each arm’s values on its observed prefix and report tick and decision denominators. A missed-meal rate with no low-energy decisions is unavailable. A failed or mismatched pair is invalid for effects. For each outcome report seasonal minus constant per root, paired mean, minimum and maximum, and the available pair count. The study is descriptive; 30 paired roots give variation within this synthetic scenario. Diverging observed prefixes may influence rates after extinction. Report prefixes explicitly and avoid inferring general survival effects from this scenario.

## Verification and output

Verify equal initial digests, exact boundary changes at ticks 25 and 50, fractional carry, zero resource-event rates, cap behavior, staged rollback and ledger conservation. Preserve existing v1 regressions and serialized outputs. Use a fresh output directory for each run. Record version, seeds, normalized scenario, version and provenance, per-tick mechanism data, pairing summaries and a separate survival file.
