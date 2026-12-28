"""Export SL-038 per-world counts and inspect frozen decisions without rerunning episodes."""

import argparse
import csv
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

from food_audit import FOOD, ROOTS, require


def summarize(folder: Path, output: Path) -> None:
    manifest = json.loads((folder / "manifest.json").read_bytes())
    coverage = json.loads((folder / "coverage.json").read_bytes())
    cells = {(c["agent"], c["row"], c["action"]): c for c in coverage}
    cases = manifest["cases"]
    require(
        len(cases) == 60
        and {(c["seed"], c["policy"]) for c in cases if c["policy"] != "training"}
        == {
            (str(seed), name)
            for seed in ROOTS
            for name in ("frozen", "heuristic", "random", "zero")
        },
        "incomplete batch",
    )
    rows = []
    totals = defaultdict(Counter)
    patches = defaultdict(set)
    diagnostics = Counter()
    for case in cases:
        name = case["policy"]
        seed = case["seed"]
        row = {
            key: case[key]
            for key in ("policy", "seed", "horizon", "average", "decisions")
        }
        for action in FOOD:
            for key, value in case[action].items():
                row[f"{action}_{key}"] = value
        rows.append(row)
        totals[name].update(
            {key: value for key, value in row.items() if type(value) is int}
        )
        if name != "frozen":
            continue
        with gzip.open(folder / f"{name}-{seed}.json.gz") as file:
            data = json.load(file)
        require(data["case"] == case, "case differs from manifest")
        for r in data["records"]:
            key = r["agent_id"], r["row"]
            patches[key].add(r["here"] > 0)
            chosen = r["intended"]
            diagnostics["positive reward with energy loss"] += int(
                sum(r["rewards"].values()) > 0 and r["after"] < r["energy"]
            )
            chosen_value = cells.get((*key, chosen), {}).get("value", 0)
            for action in ("harvest", "buy", "eat"):
                if action not in r["legal"] or action == chosen:
                    continue
                cell = cells.get((*key, action))
                history = (
                    "never legal"
                    if cell is None
                    else "updated"
                    if cell["updates"]
                    else "unchosen"
                )
                value = cell["value"] if cell else 0
                require(chosen_value >= value, "choice below legal value")
                diagnostics[f"{action} {history}"] += 1
                diagnostics[f"{action} positive"] += int(value > 0)
                diagnostics[f"{action} ties"] += int(value == chosen_value)
                diagnostics[f"{action} lost to {chosen}"] += 1
    with output.open("x", encoding="utf8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(totals, indent=2))
    print(
        len(cells),
        "legal training cells,",
        sum(c["updates"] > 0 for c in coverage),
        "updated",
    )
    print(
        len(patches),
        "frozen agent-rows,",
        sum(len(v) == 2 for v in patches.values()),
        "mixed",
    )
    print(json.dumps(diagnostics, indent=2))
    print(json.dumps(manifest["contrasts"], indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    summarize(args.folder, args.output)
