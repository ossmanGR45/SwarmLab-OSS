# ADR 0008 — World ruleset v3 movement energy

- **Status** Travel-cost implementation authorized by the owner on 2026-12-15.
- **Purpose** Isolate the energy cost of executed movement and let learners compare behavior and survival under the same policy, initial state and seasonal setting.

Every cardinal move in world rulesets v1 and v2 already costs one energy unit. V3 retains the v2 food model and lets an experiment specify an integer movement cost of 0 to 10 energy units per executed move. A move must stay inside the grid and the agent must have at least the movement cost at decision and revalidation time. Charge the full cost after a successful move, before the existing two-unit metabolism. An agent may spend its last unit moving and die that tick. Wait, rest, economy actions, and moves rejected by legality checks incur no travel charge.

The Learn pair compares one and four energy units per move. Both arms use world ruleset v3, the Rule-based policy, a 12 by 12 map, 20 agents, 60 starting energy, 100 energy capacity, 50 credits, a shared seed, and 200 ticks of alternating seasonal regrowth with no additional scheduled events. Measure movement, energy spent on movement, and low-energy decisions without eating, then inspect horizon survival. Travel energy is count of executed moves times the configured cost. Report observed coverage when comparing prefixes. A single pair describes its selected scenario and seed. Neither the policy priorities nor the renderer change.

The existing experiment JSON gains a required `movementEnergyCost` for v3. V3 also requires the `seasonalRegrowth` boolean. V1 and v2 preserve their prior fields, policies, action ordering and replay rules. V3 supports baseline policies and uses the existing decision-time metrics, snapshot, and export contracts. Different movement costs are different scenarios for the generic Compare tool.
