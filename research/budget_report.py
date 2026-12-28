"""Build the offline SL-039 review and flat result tables from verified study outputs."""

import argparse
import csv
import json
from collections import defaultdict
from math import ceil
from pathlib import Path
from statistics import mean

from budget_analysis import ARMS, records, write_csv
from budget_run import BUDGETS, FOOD, INDEX, Action, require

LABELS = {
    "heuristic": "Rule-based",
    "random": "Random",
    "zero": "Zero table",
    **{str(b): f"{b:,}" for b in BUDGETS},
}
ORDER = (*ARMS, "heuristic", "random", "zero")
STYLE = """
*{box-sizing:border-box}body{background:#fafaf7;color:#183040;margin:0;font:16px/1.55 Segoe UI,Arial,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1080px;margin:auto;padding:48px 32px 64px}header{border-top:5px solid #163548;padding-top:16px}
small,.note,figcaption{color:#49616e;font-size:.91rem}small{font-weight:650;letter-spacing:.08em}
h1,h2,h3,p,figure{margin:0}h1{font-size:clamp(2rem,4.4vw,3.35rem);letter-spacing:-.04em;line-height:1.08;margin:26px 0 20px;max-width:880px}
h2{font-size:1.65rem;line-height:1.2;letter-spacing:-.035em;margin-bottom:14px}h3{font-size:1.08rem}
section{margin-top:44px;padding-top:21px;border-top:1px solid #a8b8bf}p{max-width:83ch;margin:10px 0}
.cols{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:28px 40px;margin:22px 0}
figure{break-inside:avoid}figcaption{padding:8px 0}svg{display:block;width:100%;height:auto;overflow:visible}
.row{display:grid;grid-template-columns:6em 1fr 4.5em;align-items:center;gap:9px;font-size:.91rem;margin:8px 0}
.row b{text-align:right}.track{height:14px;background:#e3e9e9}.bar{background:#638196;height:100%}.focus .bar{background:#007863}
.focus,strong,.value{color:#006c59}.value{font-size:clamp(2rem,4vw,3rem);font-weight:680;line-height:1.1;letter-spacing:-.04em}
.panel{background:#e6f2ee;padding:22px 24px;margin:25px 0;display:flex;align-items:center;gap:24px}.panel p{margin:0}
.scroll{overflow-x:auto;margin:18px 0}table{width:100%;border-collapse:collapse;font-size:.91rem;white-space:nowrap}
th,td{text-align:right;border-bottom:1px solid #d6dede;padding:8px 10px}th:first-child,td:first-child{text-align:left;padding-left:0}
th{font-weight:600;color:#405a69}tr:last-child td{border-bottom:none}
summary{cursor:pointer;font-weight:600;padding:12px 0;color:#006c59}summary:focus-visible{outline:2px solid #006c59}
details{border-top:1px solid #d6dede;margin:14px 0}.rule{font-size:.9rem;color:#4c6372}
@media(max-width:730px){main{padding:24px 18px}.cols{grid-template-columns:1fr}.panel{display:block}.panel p{margin-top:10px}.row{font-size:.87rem}}
@media print{body{background:white}main{padding:0}.scroll{overflow:visible}details{display:none}h2,h3{break-after:avoid}table{font-size:10px}*{print-color-adjust:exact}}
"""


def pct(x):
    return "—" if x is None else f"{100 * x:.2f}%"


def pp(x):
    return f"{100 * x:+.2f}" if x else "0.00"


def ci(pair):
    return "—" if not pair else " to ".join(map(pp, pair))


def tab(head, rows):
    return (
        '<div class="scroll" tabindex="0"><table><thead><tr>'
        + "".join(f"<th>{v}</th>" for v in head)
        + "</tr></thead><tbody>"
        + "".join(
            "<tr>" + "".join(f"<td>{v}</td>" for v in row) + "</tr>" for row in rows
        )
        + "</tbody></table></div>"
    )


def bars(title, values, fmt=pct, scale=1):
    rows = ""
    for k, v in values.items():
        rows += f'<div class="row {"focus" if k == "1000" else ""}"><span>{LABELS[k]}</span><div class="track"><div class="bar" style="width:{100 * v / scale:.4f}%"></div></div><b>{fmt(v)}</b></div>'
    return f'<figure data-picture aria-label="{title}"><h3>{title}</h3>{rows}</figure>'


def traces(title, series, is_percent=True):
    averages = list(map(mean, zip(*series, strict=True)))
    top = (
        1
        if is_percent and max(map(max, series)) > 0.5
        else max(0.05, ceil(max(map(max, series)) * 20) / 20)
        if is_percent
        else max(1, ceil(max(map(max, series))))
    )
    fmt = pct if is_percent else lambda x: f"{x:.2f}"
    x = [41, 123, 205, 287, 369]

    def y(v):
        return 172 - 150 * v / top

    marks = []
    for t in (top, top / 2, 0):
        label = f"{t * 100:g}%" if is_percent else f"{t:g}"
        marks.append(
            f'<path d="M41 {y(t)}H370" stroke="#ccd6d7"/><text x="34" y="{y(t) + 4}" text-anchor="end">{label}</text>'
        )
    for pos, b in zip(x, BUDGETS, strict=True):
        marks.append(f'<text x="{pos}" y="194" text-anchor="middle">{b:,}</text>')
    for i, line in enumerate([*series, averages]):
        points = " ".join(f"{a},{y(v):.1f}" for a, v in zip(x, line, strict=True))
        stroke = (
            'stroke="#007863" stroke-width="3"'
            if i == len(series)
            else 'stroke="#79909d" stroke-opacity=".47"'
        )
        marks.append(f'<polyline points="{points}" fill="none" {stroke}/>')
    for j, v in enumerate(averages):
        marks.append(
            f'<circle cx="{x[j]}" cy="{y(v):.1f}" fill="#007863" r="{5 if j == 4 else 3}"/>'
        )
    labels = " · ".join(map(fmt, averages))
    return f'<figure data-picture aria-label="{title}"><h3>{title}</h3><svg aria-hidden="true" viewBox="0 0 400 204" font-size="12" fill="#415866">{"".join(marks)}</svg><figcaption>Mean by budget<br>{labels}</figcaption></figure>'


def intervals(primary):
    rows = [
        ("Training draws", "training"),
        ("World draws", "world"),
        ("Both axes", "joint"),
    ]
    vals = [v for _, k in rows for v in primary[k]["ci"]]
    low = min(vals)
    span = max(0.01, max(vals) - low)

    def pos(v):
        return 126 + 176 * (v - low) / span

    marks = []
    for i, (title, k) in enumerate(rows):
        a, b = primary[k]["ci"]
        y = 22 + 46 * i
        c = "#007863" if k == "joint" else "#577386"
        marks.append(
            f'<text x="0" y="{y + 4}">{title}</text><path stroke="{c}" stroke-width="3" d="M{pos(a)} {y}H{pos(b)}"/><circle cx="{pos(primary["cells"]["mean"])}" cy="{y}" r="4.5" fill="{c}"/><text x="122" y="{y + 18}">{ci((a, b))} pp</text>'
        )
    return (
        '<figure data-picture aria-label="Sources of uncertainty"><h3>95% intervals for the survival difference</h3><svg viewBox="0 0 340 145" font-size="12" fill="#415866" aria-hidden="true">'
        + "".join(marks)
        + "</svg><figcaption>Each dot marks the same paired mean. Lines show how the interval changes when we resample training replicates, worlds or both.</figcaption></figure>"
    )


def meal_followup(folder, models):
    """Exploratory survival accounting after the prespecified analysis."""
    rows = []
    for name in [*models, "heuristic", "random", "zero"]:
        for rec in records(folder / f"raw/evaluation-{name}.gz"):
            ate = set()
            died = set()
            clipped = unused = 0
            for decision in rec["rows"]:
                agent = decision[1]
                if decision[5] == INDEX[Action.EAT]:
                    ate.add(agent)
                    clipped += decision[-2] > 90
                    unused += max(0, decision[-2] - 90)
                if decision[-1] == 0:
                    died.add(agent)
            rows.append(
                {
                    "model": name,
                    "seed": rec["case"]["seed"],
                    "never_ate_died": len(died - ate),
                    "ate_died": len(ate & died),
                    "ate_survived": len(ate - died),
                    "never_ate_survived": 10 - len(died | ate),
                    "meals_capped": clipped,
                    "energy_above_cap": unused,
                }
            )
    return rows


def analyze(folder: Path, out: Path):
    out.mkdir(parents=True, exist_ok=False)
    summary = json.loads((folder / "analysis/summary.json").read_bytes())
    models = json.loads((folder / "models.json").read_bytes())
    complete = json.loads((folder / "complete.json").read_bytes())
    require(
        len(models) == 100 and not complete["failures"], "review requires full grid"
    )
    means = summary["means"]
    contrasts = summary["contrasts"]
    primary = contrasts["1000-20"]["horizon"]
    delta = primary["cells"]["mean"]
    lo, hi = primary["joint"]["ci"]
    repdata = defaultdict(list)
    with (folder / "analysis/cases.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            repdata[row["phase"], row["model"]].append(row)
    profiles = []
    for name, m in sorted(models.items()):
        r, b = map(int, name.split("-"))
        profile = {
            "replicate": r,
            "episodes": b,
            "coverage": m["updated"] / 23760,
            "legal_coverage": m["updated"] / m["visited"],
            **m,
        }
        for phase in ("development", "evaluation"):
            rows = repdata[phase, name]
            for k in ("horizon", "average", "meals", "eaters"):
                profile[phase + "_" + k] = mean(float(row[k]) for row in rows)
        profiles.append(profile)
    write_csv(out / "replicates.csv", profiles)
    lookup = {(r["replicate"], r["episodes"]): r for r in profiles}

    def series(key):
        return [[lookup[i, b][key] for b in BUDGETS] for i in range(1, 21)]

    def summary_by(key):
        return list(map(mean, zip(*series(key), strict=True)))

    def values(key):
        return {a: means["evaluation/" + a][key]["mean"] for a in ORDER}

    def counts(a):
        return summary["pooled"]["evaluation/" + a]

    effects = []
    for pair, metrics in contrasts.items():
        for k, d in metrics.items():
            e = {
                "comparison": pair,
                "metric": k,
                "pairs": d["cells"]["n"],
                "difference": d["cells"]["mean"],
            }
            for axis in ("joint", "training", "world"):
                e[axis + "_low"], e[axis + "_high"] = d[axis]["ci"] or (None, None)
                e[axis + "_reason"] = d[axis]["reason"]
            effects.append(e)
    write_csv(out / "contrasts.csv", effects)
    costs = []
    for key, cost in summary["costs"].items():
        phase, budget = key.split("/")
        costs.append({"phase": phase, "budget": budget, **cost})
    write_csv(out / "costs.csv", costs)
    groups = []
    for key, metrics in means.items():
        phase, budget = key.split("/")
        row = {"phase": phase, "budget": budget}
        for k, estimation in metrics.items():
            row[k] = estimation["mean"]
            row[k + "_defined"] = estimation["n"]
        pool = summary["pooled"][key]
        for k in ("ticks", "decisions"):
            row[k] = pool[k]
        for a in FOOD:
            for k in (
                "access",
                "users",
                "legal",
                "choices",
                "conflicts",
                "executions",
                "units",
            ):
                row[f"{a}_{k}"] = pool[f"{a}_{k}"]
        for k in ("harvest_ties", "harvest_strict"):
            row[k] = pool.get(k)
        groups.append(row)
    write_csv(out / "groups.csv", groups)
    h = values("horizon")
    avg = values("average")
    meals = values("meals")
    eaters = values("eaters")
    npos, tied, nneg = primary["signs"]
    title = (
        "Survival improved with longer training"
        if lo > 0
        else "Survival fell with longer training"
        if hi < 0
        else "The survival difference remains uncertain"
    )
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SL-039 · Training budgets</title><style>{STYLE}</style><main>
<header><small>SWARMLAB &nbsp; / &nbsp; SL-039 &nbsp; / &nbsp; RESEARCH REPORT</small>
<h1>{title}</h1><p>At tick 100, <strong>{pct(h["1000"])}</strong> of agents survived after 1,000 training episodes, compared with <strong>{pct(h["20"])}</strong> after 20. Each schedule was trained 20 times and evaluated on the same 30 fresh worlds.</p></header>
<div class="panel"><div class="value">{pp(delta)}&nbsp;pp</div><p><b>1,000 minus 20 episodes</b><br>95% joint interval of {ci((lo, hi))} percentage points. All 600 matched cells were available. Across training replicates, {npos} improved, {tied} tied and {nneg} declined.</p></div>
<section><small>01 &nbsp; HELD-OUT WORLDS</small><h2>Survival at the end and across the run</h2>
<p>Rows show training episodes followed by three shared baselines. The first measure counts survivors after 100 ticks. The second averages the living share across all 100 ticks, including zeros after extinction.</p>
<div class="cols">{bars("Alive at tick 100", h)}{bars("Mean share alive", avg)}</div>
<p class="note">Each learned budget covers 6,000 agent lives. Each baseline covers 300. Agents in one world interact. The uncertainty analysis keeps each world together.</p></section>
<section><small>02 &nbsp; REPEATABILITY</small><h2>How much did the result vary?</h2><div class="cols">{intervals(primary)}
<div><h3>Variation in paired differences</h3>"""
    html += tab(
        ["Axis", "Median", "Range", "SD"],
        [
            [name, pp(s["median"]), ci([s["min"], s["max"]]), f"{100 * s['sd']:.2f}"]
            for name, s in (
                ("Training", primary["rep_stats"]),
                ("Worlds", primary["world_stats"]),
            )
        ],
    )
    html += """<p class="note">Values in percentage points. Each training difference averages 30 worlds. Each world difference averages 20 replicates.</p></div></div>"""
    html += tab(
        ["Comparison", "Horizon Δ (pp)", "95% joint interval", "Mean survival Δ (pp)"],
        [
            [
                pair.replace("-", " vs "),
                pp(d["horizon"]["cells"]["mean"]),
                ci(d["horizon"]["joint"]["ci"]),
                pp(d["average"]["cells"]["mean"]),
            ]
            for pair, d in contrasts.items()
            if pair.split("-")[1] in ARMS
        ],
    )
    extra = contrasts["1000-500"]["horizon"]
    gap = contrasts["1000-heuristic"]["horizon"]
    html += f"<p><b>Doubling the budget from 500 to 1,000</b> changed survival by {pp(extra['cells']['mean'])} pp ({ci(extra['joint']['ci'])}). Across replicates, {extra['signs'][0]} improved and {extra['signs'][2]} declined. The 1,000-episode policy finished {abs(100 * gap['cells']['mean']):.2f} points below the rule-based reference.</p>"
    html += '<p class="note">Only 1,000 versus 20 at the horizon was primary. Other intervals are descriptive and unadjusted. A positive difference favors the first budget.</p>'
    html += (
        "<details><summary>Inspect all 20 training replicates</summary>"
        + tab(
            ["Replicate", *map(str, BUDGETS), "Δ (pp)"],
            [
                [i + 1, *map(pct, vals), pp(vals[-1] - vals[0])]
                for i, vals in enumerate(series("evaluation_horizon"))
            ],
        )
        + "</details></section>"
    )
    html += (
        '<section><small>03 &nbsp; FOOD ACCESS</small><h2>From available food to meals</h2><div class="cols">'
        + bars("Agents eating at least once", eaters)
        + bars(
            "Meals per initial agent",
            meals,
            lambda v: f"{v:.2f}",
            max(1, ceil(max(meals.values()))),
        )
        + "</div>"
    )
    html += "<p>Repeated legal decisions can refer to the same food. A long-lived agent contributes more decisions. A dash marks a rate without opportunities or choices.</p>"
    for a in FOOD:
        lines = []
        for b in ORDER:
            c = counts(b)

            def stat(k, c=c, a=a):
                return c[f"{a}_{k}"]

            rate = stat("choices") / stat("legal") if stat("legal") else None
            lines.append(
                [
                    LABELS[b],
                    *[
                        f"{stat(k):,}"
                        for k in (
                            "access",
                            "legal",
                            "choices",
                            "conflicts",
                            "executions",
                        )
                    ],
                    pct(rate),
                    pct(means["evaluation/" + b][f"{a}_choice_rate"]["mean"]),
                    pct(
                        stat("executions") / stat("choices")
                        if stat("choices")
                        else None
                    ),
                    pct(means["evaluation/" + b][f"{a}_execution_rate"]["mean"]),
                ]
            )
        html += f"<h3>{a.title()}</h3>" + tab(
            [
                "Budget",
                "Agents with access",
                "Legal",
                "Chosen",
                "Blocked",
                "Executed",
                "Choice %",
                "Mean choice %",
                "Execution %",
                "Mean execution %",
            ],
            lines,
        )
    html += '<p class="note">Choice rates divide intentions by legal decisions. Execution rates divide completed actions by intentions. The first rate in each pair pools decisions. The mean weights each defined run equally. Each execution transferred one food unit. Counts include ten agent starts per case.</p>'
    html += (
        "<details><summary>Why was a legal harvest passed up?</summary>"
        + tab(
            ["Episodes", "Higher Q-value", "Tied value", "Share strictly lower"],
            [
                [
                    LABELS[a],
                    counts(a)["harvest_strict"],
                    counts(a)["harvest_ties"],
                    pct(
                        counts(a)["harvest_strict"] / miss
                        if (
                            miss := counts(a)["harvest_legal"]
                            - counts(a)["harvest_choices"]
                        )
                        else None
                    ),
                ]
                for a in ARMS
            ],
        )
        + "<p>A strict loss means the chosen action had a higher learned value than Harvest. Ties follow the fixed action order.</p></details></section>"
    )
    followup = meal_followup(folder, models)
    write_csv(out / "exploratory-meals.csv", followup)
    html += "<section><small>EXPLORATORY FOLLOW-UP</small><h2>Who survived after eating?</h2><p>These counts split each budget’s 6,000 lives by meal history and final outcome. The three baseline rows each cover 300 lives. A capped meal began above 90 energy, leaving less than ten units of headroom.</p>"
    totals = {}
    for a in ORDER:
        selected = [x for x in followup if x["model"].split("-")[-1] == a]
        totals[a] = [
            sum(r[k] for r in selected)
            for k in (
                "never_ate_died",
                "ate_died",
                "ate_survived",
                "never_ate_survived",
                "meals_capped",
            )
        ]
    html += tab(
        [
            "Budget",
            "Died without eating",
            "Ate, died",
            "Ate, survived",
            "Survived without eating",
            "Capped meals",
        ],
        [[LABELS[a], *totals[a]] for a in ORDER],
    )
    diff = [x - y for x, y in zip(totals["1000"], totals["500"], strict=True)]
    html += f"<p>Change from 500 to 1,000 episodes across the same evaluation grid: {diff[0]:+,} deaths without eating, {diff[1]:+,} deaths after eating and {diff[2] + diff[3]:+,} survivors. These group totals cannot tell us whether a particular meal changed an individual outcome.</p></section>"
    dev = {
        "development_horizon": "Survival at tick 100",
        "development_average": "Mean survival",
        "development_meals": "Meals per initial agent",
        "coverage": "Table entries updated",
    }
    html += '<section><small>04 &nbsp; DEVELOPMENT ONLY</small><h2>How the five budgets compare during development</h2><p>Each thin line follows one replicate across five independently initialized schedules on matched training prefixes. Green shows the mean. The horizontal axis uses equally spaced budget categories. Survival and meals use ten development worlds. Coverage uses training records.</p><div class="cols">'
    html += (
        "".join(
            traces(label, series(k), k != "development_meals")
            for k, label in dev.items()
        )
        + "</div>"
    )
    passed = []
    for key in dev:
        vals = summary_by(key)
        passed.append(
            all(
                abs(vals[i] - vals[i - 1])
                < (0.1 if key == "development_meals" else 0.01)
                for i in (3, 4)
            )
        )
    html += f"<p><strong>Plateau criterion {'met' if all(passed) else 'not met'}.</strong> Both final changes must be under one percentage point for both survival measures and coverage, and under 0.1 for meals. {sum(passed)} of four measures passed. This is a descriptive check for flattening.</p>"
    html += (
        tab(
            ["Episodes", "Updates / all cells", "Updates / visited cells"],
            [
                [LABELS[a], pct(x), pct(y)]
                for a, x, y in zip(
                    ARMS,
                    summary_by("coverage"),
                    summary_by("legal_coverage"),
                    strict=True,
                )
            ],
        )
        + '<p class="note">Coverage counts distinct agent, state and action entries updated at least once. The full table has 23,760 entries. Visited entries include only actions legal during training.</p></section>'
    )
    costs = summary["costs"]
    html += "<section><small>05 &nbsp; RESOURCES</small><h2>What the extra episodes cost</h2>"
    cost_rows = []
    for a in ARMS:
        c = costs["training/" + a]
        gain = (h[a] - h["20"]) * 100
        extra = (c["seconds"] - costs["training/20"]["seconds"]) / 20
        cost_rows.append(
            [
                LABELS[a],
                f"{c['cases']:,}",
                f"{c['decisions']:,}",
                f"{c['cpu']:.1f}",
                f"{c['seconds'] / 20:.2f}",
                f"{extra / gain:.2f}" if gain > 0 else "—",
            ]
        )
    html += tab(
        ["Episodes", "Runs", "Decisions", "CPU s", "Wall s / model", "Extra s / pp"],
        cost_rows,
    )
    html += f"<p>One local CPU process took {complete['wall'] / 60:.1f} minutes for data collection. Analysis took {summary['analysis_seconds']:.1f} seconds. Per-model timings measure episode execution. Incremental wall seconds per positive percentage point compare each budget with 20. A dash means no positive gain.</p></section>"
    html += """<section><small>06 &nbsp; INTERPRETATION</small><h2>What this experiment measures</h2><p>Ten agents started each 10 × 11 world with 100 energy and 50 credits. No shocks were scheduled. Each agent used a separate table. The learning rate was 0.10 and the discount was 0.95. The world, reward and observation encoding stayed at v1.</p><p>Exploration declined linearly from 1 to 0.05 over each training schedule. Longer schedules also explore for longer. The study cannot separate slower decay from additional experience. Evaluation disabled learning and exploration.</p><p>Intervals use 10,000 paired bootstrap draws over training replicates and worlds. The same indices apply to all budgets. These are synthetic, short-horizon results conditional on this environment. They do not establish convergence or identify a universally optimal budget.</p></section></main></html>"""
    (out / "index.html").write_text(html, encoding="utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    analyze(args.folder, args.out)
