"""Reduce raw SL-039 decisions and compute crossed, paired intervals."""

import argparse
import csv
import gzip
import json
from collections import Counter, defaultdict
from hashlib import sha256
from math import sumprod
from pathlib import Path
from random import Random
from statistics import mean, median, stdev
from time import perf_counter, process_time

import budget_run as runner
from budget_run import (
    ACTIONS,
    BASELINES,
    BITS,
    BUDGETS,
    FOOD,
    INDEX,
    PLAN,
    Action,
    frozen,
    load_checkpoint,
    require,
)

R = 20
W = 30
N = 10000
ARMS = tuple(map(str, BUDGETS))
OUTCOMES = ["horizon", "average", "meals", "eaters"] + [
    f"{a}_{k}" for a in FOOD for k in ("choice_rate", "execution_rate")
]
COUNTS = ("legal", "choices", "conflicts", "executions", "units", "access", "users")


def records(path: Path):
    with gzip.open(path, "rt", encoding="utf8") as file:
        for line in file:
            yield json.loads(line)


def summarize(case, rows, policy):
    living = case["living"]
    require(len(rows) == case["decisions"] == 10 + sum(living[:-1]), "decision count")
    result = {
        k: case[k] for k in ("model", "seed", "phase", "decisions", "ticks", "stop")
    }
    result.update(horizon=living[-1] / 10, average=sum(living) / 1000)
    for a in FOOD:
        legal = [r for r in rows if r[3] & BITS[a]]
        choices = [r for r in legal if r[4] == INDEX[a]]
        done = [r for r in rows if r[5] == INDEX[a]]
        conflicts = sum(r[6] is not None for r in choices)
        require(len(choices) == len(done) + conflicts, "unmatched choices")
        for k, v in zip(
            COUNTS,
            (
                len(legal),
                len(choices),
                conflicts,
                len(done),
                len(done),
                len({r[1] for r in legal}),
                len({r[1] for r in done}),
            ),
            strict=True,
        ):
            result[f"{a}_{k}"] = v
        for k, n, d, reason in (
            ("choice", len(choices), len(legal), "no opportunities"),
            ("execution", len(done), len(choices), "no choices"),
        ):
            result[f"{a}_{k}_rate"] = n / d if d else None
            result[f"{a}_{k}_reason"] = None if d else reason
    result["meals"] = result["eat_units"] / 10
    result["eaters"] = result["eat_users"] / 10
    losses = ties = 0
    if policy is not None:
        for _, i, s, mask, intent, *_rest in rows:
            if mask & BITS[Action.HARVEST] and intent != INDEX[Action.HARVEST]:
                gap = policy.q_value(i, s, ACTIONS[intent]) - policy.q_value(
                    i, s, Action.HARVEST
                )
                require(gap >= 0, "non-greedy action")
                losses += gap > 0
                ties += gap == 0
    result["harvest_strict"] = losses if policy else None
    result["harvest_ties"] = ties if policy else None
    return result


def draws(seed: int, n=N):
    rng = Random(seed)
    for _ in range(n):
        r = Counter(rng.choices(range(R), k=R))
        w = Counter(rng.choices(range(W), k=W))
        a = list(map(float, map(r.__getitem__, range(R))))
        b = list(map(float, map(w.__getitem__, range(W))))
        yield a, b, [i * j for i in a for j in b]


def describe(values):
    vals = [v for v in values if v is not None]
    if not vals:
        return {"n": 0, "mean": None, "reason": "no defined cells"}
    return {
        "n": len(vals),
        "mean": mean(vals),
        "median": median(vals),
        "min": min(vals),
        "max": max(vals),
        "sd": stdev(vals) if len(vals) > 1 else None,
    }


def margins(values):
    return [sum(values[i : i + W]) for i in range(0, R * W, W)], [
        sum(values[j::W]) for j in range(W)
    ]


def ratio(n, d):
    return n / d if d else None


def interval(samples, valid):
    samples.sort()
    n = len(samples)
    return (
        [samples[(n - 1) // 40], samples[(39 * n - 1) // 40]] if valid and n else None
    )


def effect(values, weights, complete=True):
    numer = [0.0 if v is None else float(v) for v in values]
    denom = [float(v is not None) for v in values]
    nr, nw = margins(numer)
    dr, dw = margins(denom)
    row = [ratio(a, b) for a, b in zip(nr, dr, strict=True)]
    col = [ratio(a, b) for a, b in zip(nw, dw, strict=True)]
    missing = [
        f"{i // W + 1:02}/{i % W + 1:02}" for i, v in enumerate(values) if v is None
    ]
    out = {
        "cells": describe(values),
        "missing": missing,
        "replicates": row,
        "worlds": col,
        "rep_stats": describe(row),
        "world_stats": describe(col),
        "signs": [
            sum(v > 0 for v in row if v is not None),
            row.count(0),
            sum(v < 0 for v in row if v is not None),
        ],
    }
    sufficient = (
        complete and sum(x > 0 for x in dr) >= 2 and sum(x > 0 for x in dw) >= 2
    )
    for j, (name, x, y) in enumerate(
        (("training", nr, dr), ("world", nw, dw), ("joint", numer, denom))
    ):
        samples = []
        if sufficient:
            for weight in weights:
                d = sumprod(weight[j], y) if missing else R * W
                if d:
                    samples.append(sumprod(weight[j], x) / d)
        empty = len(weights) - len(samples) if sufficient else None
        out[name] = {
            "ci": interval(samples, sufficient and empty == 0),
            "empty": empty,
            "reason": None
            if sufficient and not empty
            else "empty draws"
            if sufficient
            else "incomplete survival grid or insufficient axes",
        }
    return out


def arm(name):
    return name.split("-")[-1]


def write_csv(path, rows):
    with path.open("x", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def analyze(folder: Path, out: Path):
    start, cpu = perf_counter(), process_time()
    require(not (folder / "invalid.json").exists(), "invalid study")
    completion = json.loads((folder / "complete.json").read_bytes())
    frozen_hashes = json.loads((folder / "freeze.json").read_bytes())["hashes"]
    for path in (
        PLAN,
        runner.PROTOCOL,
        Path(runner.__file__),
        Path(__file__),
        runner.HERE / "food_audit.py",
        runner.LOCKFILE,
    ):
        require(
            runner.text_digest(path) == frozen_hashes[path.name], "frozen input drift"
        )

    def guard():
        require(completion["wall"] + perf_counter() - start < 3600, "study deadline")

    guard()
    require(
        sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) + 32 * 1024**2
        < runner.LIMIT,
        "analysis space",
    )
    out.mkdir(parents=True, exist_ok=False)
    config = json.loads(PLAN.read_bytes())
    models = json.loads((folder / "models.json").read_bytes())
    costs = defaultdict(Counter)
    for line in (folder / "cases.jsonl").open():
        case = json.loads(line)
        cost = costs[case["phase"] + "/" + arm(case["model"])]
        cost.update(
            {k: case[k] for k in ("ticks", "decisions", "raw_bytes", "seconds", "cpu")}
        )
        cost["cases"] += 1
    grid = {}
    cases = []
    pooled = defaultdict(Counter)
    for name in (*models, *BASELINES):
        policy = None
        if name in models:
            path = folder / f"models/{name}.json"
            require(
                sha256(path.read_bytes()).hexdigest() == models[name]["file"],
                "model drift",
            )
            policy = frozen(name, 0, load_checkpoint(path))
        for phase in ("development", "evaluation"):
            for record in records(folder / f"raw/{phase}-{name}.gz"):
                c = record["case"]
                if c["stop"] == "timeout":
                    continue
                row = summarize(c, record["rows"], policy)
                key = phase, name, c["seed"]
                require(key not in grid, "duplicate cell")
                grid[key] = row
                cases.append(row)
                pooled[phase + "/" + arm(name)].update(
                    {k: v for k, v in row.items() if type(v) is int}
                )
    write_csv(out / "cases.csv", cases)
    weights = list(draws(int(config["bootstrap"])))
    contrasts = {}
    matrices = {}
    means = {}
    for a in (*ARMS, *BASELINES):
        for phase in ("development", "evaluation"):
            selected = [
                r for r in cases if r["phase"] == phase and arm(r["model"]) == a
            ]
            means[phase + "/" + a] = {
                k: describe([r[k] for r in selected]) for k in OUTCOMES
            }
        names = [f"{r:02}-{a}" if a in ARMS else a for r in range(1, R + 1)]
        matrices[a] = [
            grid.get(("evaluation", name, seed), {})
            for name in names
            for seed in config["evaluation"]
        ]
    pairs = (
        [(a, "20") for a in ARMS[1:]]
        + list(zip(ARMS[2:], ARMS[1:-1], strict=True))
        + [(a, b) for a in ARMS for b in BASELINES]
    )
    for a, b in pairs:
        guard()
        cells = list(zip(matrices[a], matrices[b], strict=True))
        complete = all(x and y for x, y in cells)
        contrasts[a + "-" + b] = {}
        for key in OUTCOMES:
            values = [
                x[key] - y[key]
                if x.get(key) is not None and y.get(key) is not None
                else None
                for x, y in cells
            ]
            contrasts[a + "-" + b][key] = effect(values, weights, complete)
    baselines = {}
    for name in BASELINES:
        baselines[name] = {}
        for k in OUTCOMES:
            vs = [v.get(k) for v in matrices[name][:W]]
            counts = [float(v is not None) for v in vs]
            nums = [float(v or 0) for v in vs]
            samples = [
                sumprod(nums, w) / d for _, w, _ in weights if (d := sumprod(counts, w))
            ]
            baselines[name][k] = {
                "ci": interval(samples, len(samples) == N and sum(counts) >= 2),
                "empty": N - len(samples),
            }
    guard()
    report = {
        "analysis_seconds": perf_counter() - start,
        "analysis_cpu": process_time() - cpu,
        "contrasts": contrasts,
        "means": means,
        "pooled": pooled,
        "costs": costs,
        "baseline_intervals": baselines,
    }
    (out / "summary.json").write_text(
        json.dumps(report, allow_nan=False, indent=1), encoding="utf8"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    analyze(args.folder, args.out)
