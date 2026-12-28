# SL-038 · Food opportunity audit v1

Prespecified against main 47640ab before generating diagnostics. We suspect frozen agents pass up legal food actions. The primary diagnostic is Eat choices per legal Eat decision, frozen versus heuristic. Describe access, Harvest, contention and survival to distinguish competing explanations. Repeated decisions can represent the same food. A legal action need not be beneficial.

## Design

Use the [original plan](evaluation-v1/plan.json) and [learning rules](../docs/AI_DESIGN.md). Reproduce training on roots 0–19 once with instrumentation and once without, with the original epsilon schedule and no shock. Require the archived table digest. No tuning, adaptation or extra training. On development roots 38001–38010 inclusive compare frozen trained, frozen zero (both epsilon zero), heuristic and random, with identical initial hashes per root. Use the no-shock control only, ten agents, 10 × 11, ticks 0–99 or extinction. Exclude all historical roots and the selected Agent 6 replay from estimates. The same numeric agent ID in fresh worlds has no special status.

One local CPU process, 120 episodes including plain parity copies, at most 12,000 ticks. Stop on failure and retain the error and completed cases. Invalidate incomplete batches or mismatches and report them before interpretation. Compare ordered actions including conflicts, final state and Q bytes with capture off for each run. Require frozen tables unchanged.

## Measurements

Save configuration, versions, revision, environment, times, seeds, initial and final digests and stop reasons. For every acting agent retain tick, encoded row, current patch, inventory, energy before and after, legal mask, intent, execution, conflict, reward components and death or time limit. Count legal visits, intended selections and actual learning callbacks by agent, row and action. Record resulting values, including unchanged updates. Examine training coverage of missed frozen choices and whether rows pool distinct local food situations.

For Harvest and Eat separately count legal decisions, intentions, blocked intentions, executions and units. Match each execution to a one-unit ledger transfer at that tick for that agent. Report intentions/legal and executions/intentions, using null with no opportunities or no choices as appropriate. Report agents with access and meals to distinguish repeated access from broad coverage. Inspect energy and deaths even after meals.

Report horizon survival first, then mean survival (sum of post-tick living counts / 1,000 with zeros after extinction), then diagnostics by seed and policy. Show pooled decision counts and rates. For frozen minus heuristic survival and primary rate use unweighted mean paired root differences with nearest-rank 95% percentile intervals from 10,000 paired resamples (Python Random seeded 38000 per contrast). Disclose and omit undefined pairs only for the affected contrast, omit intervals below two pairs. These descriptive intervals reflect ten development worlds conditional on one table. No causal mechanism, generalization or policy ranking follows.
