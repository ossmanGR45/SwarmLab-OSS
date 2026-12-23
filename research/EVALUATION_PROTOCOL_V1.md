# SL-020 held-out evaluation protocol v1

This plan was fixed before held-out execution. The [machine-readable plan](evaluation-v1/plan.json) specifies the scenarios, roots, conditions, contrasts and analysis seed. The freeze record identifies the single trained checkpoint used in every frozen run.

The freeze record fingerprints the plan, protocol, runner, checkpoint file, dependency lock and runtime Git tree. Text fingerprints use LF line endings so Windows and Linux checkouts identify the same contents. The checkpoint table and compressed measurements have byte-level digests.

## Design

The study asks whether the fixed trained Q-table improves the fraction alive after 100 ticks compared with the zero-table greedy policy under resource scarcity. Both policies use the same action masks, encoding, reward, legal-action tie order and disabled learning and exploration. A uniform legal-action baseline and the v1 heuristic provide secondary references. There is one checkpoint training schedule and no tuning or checkpoint selection among candidates.

The two scenarios start with ten agents on a 10 × 11 grid, cap energy at 100, and give each agent 100 energy and 50 credits. The scarcity scenario has zero global food regeneration on ticks 30–39. The control has no shock. The training schedule uses 20 fresh no-shock worlds with ordered roots `0` through `19`, alpha `0.10`, gamma `0.95` and linear epsilon `1.00` to `0.05`. Training always uses reward v1. Evaluation records reward v1 across all four policies.

Each of the 30 roots is run once per policy and scenario, for 240 planned runs. For index 01 through 30, use the unsigned big-endian integer represented by the first eight SHA-256 bytes of the ASCII text `SwarmLab/SL-020/evaluation-v1/held-out/{index}`. The committed list preserves the exact order as unsigned decimal strings. Admission checks uniqueness and disjointness from training, tuning and all SL-012 pilot roots. Each root fixes world initialization and scheduler streams across its policies and scenarios. Verify initial-state hashes against the raw records. Reusing each root in both scenarios preserves this match and does not create 60 independent seeds. The first root is the prespecified reproduction sample.

## Outcomes and analysis

- The primary outcome is frozen minus untrained horizon survival in the scarcity scenario, expressed as a mean paired difference in percentage points.
- A secondary outcome is mean survival over the fixed 100-tick horizon. Sum the recorded post-metabolism living counts and divide by 1,000 agent-ticks. Following observed extinction, the remaining horizon contributes zero survivors to this outcome and to horizon survival. The raw tick series always ends at the last observation.
- Report both outcomes in each scenario for all four policies. Report frozen minus untrained, heuristic and random as seed-paired contrasts. The other contrasts and outcomes are secondary and their intervals are unadjusted. Report the existing energy recovery criterion as counts by recovery outcome and the median ticks among recoveries, if any.
- For each contrast, resample complete seed-pair differences with replacement 10,000 times using `random.Random` and the prespecified analysis root. Take the nearest-rank 2.5th and 97.5th percentiles of the bootstrap mean. Record the complete pair count, missing roots, mean and interval. Group summaries include the median, nearest-rank quartiles and full observed range. With fewer than two complete pairs, omit the bootstrap interval. A degenerate interval reflects identical observed paired differences and limited resolution.
- Each case has a 30-second wall budget, checked between ticks. Record failures and timeouts with any observed prefix. Incomplete cases supply no outcome for the two fixed-horizon measures and are retained with their reason. Complete-case summaries disclose missing pairs without imputation. A violated initial-state match, changed frozen table or seed overlap invalidates the study.

The analysis is conditional on this synthetic model, particular scenario, training schedule and checkpoint. With one trained checkpoint it measures variation over held-out evaluation roots. Variation across training schedules or checkpoints and relevance to real populations require separate evidence.
