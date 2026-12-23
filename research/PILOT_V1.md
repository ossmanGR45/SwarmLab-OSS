# SL-012 development pilot

This pilot exercises reproducible training, pairing, metrics and profiling. It uses three development seeds and is too small to estimate policy performance beyond these cases. The final evaluation seed set stays separate. The [raw run record](pilot-v1.json) contains the training reports, checkpoint table digest, configuration, tick rows and profile measurements.

## Paired scarcity scenario

A 10 × 11 grid starts with 10 agents and runs up to 100 ticks. Global regeneration is zero on ticks 30–39. The four conditions share each scenario and scheduler root. Random, heuristic, untrained greedy Q-learning and trained frozen Q-learning each run once for roots `101`, `102` and `103`. Four training episodes use roots `1001`–`1004` and the default linear epsilon schedule without the pilot shock. The checkpoint is saved and reloaded before frozen evaluation. Both greedy conditions evaluate with learning and exploration disabled. Reward v1 is measured for every policy.

| Policy | Survivors at horizon by seed 101 / 102 / 103 | Executed ticks by seed 101 / 102 / 103 |
| --- | --- | --- |
| Random | 0 / 0 / 0 | 53 / 68 / 53 |
| Heuristic | 10 / 10 / 10 | 100 / 100 / 100 |
| Untrained greedy Q | 0 / 0 / 0 | 34 / 34 / 34 |
| Trained frozen Q | 0 / 0 / 0 | 68 / 66 / 82 |

Trained minus untrained horizon survival was zero in all three pairs. Differences in executed ticks were +34, +32 and +48, with a median of +34. Every random and Q-learning run ended in extinction. The heuristic reached the horizon in every pair but never met the prespecified energy recovery streak. No case timed out or failed. The small sample and one scenario make across-seed uncertainty unresolved. These development outcomes do not establish general policy rankings.

## Process profiling

The heuristic used the default 20 × 20 grid, no shocks and a 1,000-tick horizon. All five isolated processes reached the horizon. Wall time covers world initialization through the last measured tick. Peak RSS is Windows process peak working set and includes the interpreter. Metrics ran on every tick. Snapshots were sampled in memory and discarded, and the profile retained coverage and timing summaries. Startup of the subprocess, serialization and storage were outside the timer.

| Population | Runs | Median wall seconds (range) | Peak MiB (range) | Ticks per second (range) |
| --- | --- | --- | --- | --- |
| 50 | 2 | 1.493 (1.492–1.494) | 26.0–26.2 | 669–670 |
| 100 | 2 | 2.959 (2.940–2.977) | 26.3–26.3 | 336–340 |
| 500 | 1 | 10.385 | 28.1 | 96 |

The host ran Windows 11 x64 with CPython 3.14.6, an AMD Ryzen 5 7535HS, 12 logical CPUs and 16,452,968,448 bytes of reported physical RAM. This measures one host and one policy. Peak RAM and runtime for concurrent runs, the API, and the browser were outside the pilot. The 500-agent case had a single repetition and ended with 304 survivors.

## Reproduction

From the repository root with the locked backend environment installed, use the [pilot runner](run_pilot.py).

```powershell
uv run --project backend --no-sync python research/run_pilot.py --out artifacts/sl-012/pilot-v1.json
uv run --project backend --no-sync python research/run_pilot.py --pair-seed 101 --out artifacts/sl-012/replay-101.json
```

The initial measurement used backend commit `4b92e0f` with the then-uncommitted pilot script. The raw report records the script hash and dependency lock digest. Replaying seed 101 reproduced the checkpoint table digest and the physical metrics and coverage for all four policies. Timing and peak memory vary across executions. The final living count divided by the initial cohort in each raw case matched its reported horizon survival, including zero after extinction.
