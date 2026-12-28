"""Independent replay and record checks for a completed, fully paired SL-039 batch."""

import argparse
import csv
import gzip
import json
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from math import isclose
from pathlib import Path
from random import Random

from swarmlab.simulation.baselines import BaselinePolicy
from swarmlab.simulation.checkpoints import load_checkpoint
from swarmlab.simulation.training import evaluate


def check(value, context):
    if not value:
        raise ValueError(context)


def bootstrap(deltas, seed):
    rng = Random(int(seed))
    samples = []
    for _ in range(10000):
        rows = rng.choices(range(20), k=20)
        cols = rng.choices(range(30), k=30)
        samples.append(sum(deltas[i][j] for i in rows for j in cols) / 6000)
    samples.sort()
    return samples[249], samples[9749]


def raw_counts(rows, actions, record):
    for a in ("harvest", "eat", "buy"):
        k = actions.index(a)
        legal = [r[1] for r in rows if (r[3] >> k) & 1]
        done = [r[1] for r in rows if r[5] == k]
        choices = sum(r[4] == k for r in rows)
        for key, count in {
            "legal": len(legal),
            "executions": len(done),
            "units": len(done),
            "access": len(set(legal)),
            "users": len(set(done)),
            "choices": choices,
            "conflicts": choices - len(done),
        }.items():
            check(int(record[a + "_" + key]) == count, (a, key))
        for key, n, d in (
            ("choice", choices, len(legal)),
            ("execution", len(done), choices),
        ):
            v = record[f"{a}_{key}_rate"]
            check(
                float(v) == n / d if d else not v and record[f"{a}_{key}_reason"],
                (a, key),
            )


def verify(folder: Path):
    cfg = json.loads(Path(__file__).with_name("budget-v1.json").read_bytes())
    check(
        not json.loads((folder / "complete.json").read_bytes())["failures"],
        "incomplete batch",
    )
    models = json.loads((folder / "models.json").read_bytes())
    summary = json.loads((folder / "analysis/summary.json").read_bytes())
    cases = {}
    seeds = {}
    with (folder / "cases.jsonl").open() as src:
        for line in src:
            item = json.loads(line)
            key = item["phase"], item["model"], item["seed"]
            check(
                key not in cases
                and seeds.setdefault(key[2], item["initial"]) == item["initial"],
                key,
            )
            cases[key] = item
    check(len(cases) == 37620, "episode total")
    with (folder / "analysis/cases.csv").open(newline="") as f:
        csv_rows = {(c["phase"], c["model"], c["seed"]): c for c in csv.DictReader(f)}
    check(len(csv_rows) == 4120, "evaluation coverage")
    checks = 0
    decisions = 0
    actions = cfg["actions"]
    models_expected = [f"{r:02}-{b}" for r in range(1, 21) for b in cfg["budgets"]]
    check(set(models_expected) == set(models), "models")
    for name in [*models_expected, "zero", "heuristic", "random"]:
        phases = ["development", "evaluation"]
        if name in models:
            phases.extend(["training", "check"])
            path = folder / f"models/{name}.json"
            cp = load_checkpoint(path)
            info = models[name]
            check(
                sha256(path.read_bytes()).hexdigest() == info["file"]
                and cp.table_sha256 == info["table"],
                name,
            )
            rep, budget = map(int, name.split("-"))
            ordered = cfg["training"][rep - 1][:budget]
            check(list(map(str, cp.plan.seeds.training)) == ordered, name)
            check(list(map(str, cp.plan.seeds.held_out)) == cfg["evaluation"], name)
            for seed, eps in zip(ordered, cp.plan.epsilon_schedule(), strict=True):
                check(cases["training", name, seed]["epsilon"] == eps, name)
            check(
                cases["training", name, ordered[-1]]["table"] == cp.table_sha256, name
            )
            for field in ("final", "actions", "living", "table"):
                check(
                    cases["check", name, "38001"][field]
                    == cases["development", name, "38001"][field],
                    name,
                )
        for phase in phases:
            masks = Counter()
            choices = Counter()
            with gzip.open(folder / f"raw/{phase}-{name}.gz") as src:
                for line in src:
                    rec = json.loads(line)
                    c = rec["case"]
                    rows = rec["rows"]
                    key = phase, name, c["seed"]
                    saved = cases[key]
                    check({**c, "raw_bytes": saved["raw_bytes"]} == saved, key)
                    check(c["decisions"] == len(rows), key)
                    decisions += len(rows)
                    checks += 1
                    if phase == "training":
                        masks.update((r[1], r[2], r[3]) for r in rows)
                        choices.update((r[1], r[2], actions[r[4]]) for r in rows)
                    else:
                        living = [0] * c["ticks"]
                        for row in rows:
                            living[row[0]] += int(row[-1] > 0)
                        check(living == c["living"], key)
                        if phase != "check":
                            record = csv_rows[key]
                            check(
                                float(record["horizon"]) == living[-1] / 10
                                and float(record["average"]) == sum(living) / 1000,
                                key,
                            )
                            raw_counts(rows, actions, record)
            if phase == "training":
                visits = Counter()
                for (i, s, mask), count in masks.items():
                    for idx, a in enumerate(actions):
                        if mask & (1 << idx):
                            visits[i, s, a] += count
                with gzip.open(folder / f"coverage/{name}.gz") as f:
                    cells = json.load(f)
                check(
                    len(visits) == len(cells) == info["visited"]
                    and len(choices) == info["updated"],
                    name,
                )
                for i, s, a, v, p, u in cells:
                    check(v == visits[i, s, a] and p == u == choices[i, s, a], name)
    check(checks == len(cases), "raw count")
    seed = cfg["evaluation"][0]
    for name in [f"01-{b}" for b in cfg["budgets"]] + ["random", "zero", "heuristic"]:
        cp = load_checkpoint(
            folder / f"models/{name if name in models else '01-20'}.json"
        )
        if name == "zero":
            cp = replace(cp, table_bytes=bytes(len(cp.table_bytes)))
        baseline = BaselinePolicy(name) if name in ("random", "heuristic") else None
        replay = evaluate(cp, int(seed), baseline=baseline)
        original = cases["evaluation", name, seed]
        check(
            replay.actions_sha256 == original["actions"]
            and replay.initial_state_sha256 == original["initial"]
            and replay.surviving_agents == original["living"][-1]
            and replay.ticks_executed == original["ticks"]
            and replay.stop_reason == original["stop"],
            name,
        )
    for arm in [*map(str, cfg["budgets"]), "zero", "random", "heuristic"]:
        for phase in ("development", "evaluation"):
            selected = [
                c
                for (p, m, s), c in csv_rows.items()
                if p == phase and m.split("-")[-1] == arm
            ]
            group = phase + "/" + arm
            for metric, stats in summary["means"][group].items():
                nums = [float(row[metric]) for row in selected if row[metric]]
                check(
                    len(nums) == stats["n"]
                    and (not nums or isclose(sum(nums) / len(nums), stats["mean"])),
                    (group, metric),
                )
            for metric, n in summary["pooled"][group].items():
                check(sum(int(row[metric]) for row in selected) == n, (group, metric))

    def survivors(r, b, s):
        return cases["evaluation", f"{r:02}-{b}", s]["living"][-1]

    delta = [
        [survivors(r, 1000, s) - survivors(r, 20, s) for s in cfg["evaluation"]]
        for r in range(1, 21)
    ]
    primary = summary["contrasts"]["1000-20"]["horizon"]
    check(
        isclose(sum(map(sum, delta)) / 6000, primary["cells"]["mean"], abs_tol=1e-12),
        "primary mean",
    )
    ci = bootstrap(delta, cfg["bootstrap"])
    check(
        all(
            isclose(x, y, abs_tol=1e-12)
            for x, y in zip(ci, primary["joint"]["ci"], strict=True)
        ),
        "bootstrap",
    )
    print(
        "Verified episodes",
        checks,
        "decisions",
        decisions,
        "replays",
        8,
        "primary interval",
        ci,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    verify(parser.parse_args().folder)
