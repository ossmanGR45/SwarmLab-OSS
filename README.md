# SwarmLab frozen evaluation runtime

This branch preserves the source and inputs from the historical study at 9ec4967.
The repository history is new. The original identities remain in the data.
Use Python 3.14 and uv 0.13.12 in a clean Git checkout of this branch.

```sh
uv sync --project backend --locked
uv run --project backend --no-sync python research/run_evaluation.py check-plan
uv run --project backend --no-sync python research/run_evaluation.py verify
uv run --project backend --no-sync python research/run_evaluation.py replay
```

The [protocol](research/EVALUATION_PROTOCOL_V1.md) defines the four conditions,
two scenarios and 30 held-out roots. The current lab and report are on main.
Use this historical environment only for local reproduction of the study.
