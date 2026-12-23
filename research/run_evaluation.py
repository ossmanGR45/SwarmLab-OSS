"""Freeze, execute and reproduce the prespecified SL-020 study on local CPU."""

import argparse
import gzip
import json
import subprocess
from collections import Counter, defaultdict
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from random import Random
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Any

from run_pilot import host_hardware
from swarmlab.experiment import ExperimentConfig, PolicyKind
from swarmlab.simulation.agents import AgentConfig
from swarmlab.simulation.baselines import HeuristicPolicy, RandomPolicy
from swarmlab.simulation.checkpoints import (
    BuildProvenance,
    SeedManifest,
    TrainingCheckpoint,
    TrainingPlan,
    load_checkpoint,
    save_checkpoint,
)
from swarmlab.simulation.episode import PolicyEpisode
from swarmlab.simulation.events import (
    EVENT_RULESET_VERSION,
    EventKind,
    Multiplier,
    ScheduledEvent,
)
from swarmlab.simulation.metrics import (
    METRIC_SCHEMA_VERSION,
    MetricsCollector,
    ShockWindow,
)
from swarmlab.simulation.q_learning import (
    Q_ENCODING_VERSION,
    Q_LEARNING_VERSION,
    QLearningConfig,
    QLearningPolicy,
)
from swarmlab.simulation.randomness import RNG_VERSION
from swarmlab.simulation.reporting import canonical_json, state_digest
from swarmlab.simulation.rewards import REWARD_VERSION, QLearningReward
from swarmlab.simulation.scheduler import Simulation
from swarmlab.simulation.training import restore_learner, train
from swarmlab.simulation.world import WORLD_RULESET_VERSION, WorldConfig

PROJECT = Path(__file__).resolve().parents[1]
STUDY = Path(__file__).resolve().with_name("evaluation-v1")
PLAN = STUDY / "plan.json"
PROTOCOL = PROJECT / "research/EVALUATION_PROTOCOL_V1.md"
FREEZE = STUDY / "freeze.json"
CHECKPOINT = STUDY / "checkpoint.json"
LOCKFILE = PROJECT / "backend/uv.lock"
RAW_NAME = "raw.jsonl.gz"
SUMMARY_NAME = "summary.json"
VERSIONS = {
    "world_ruleset": WORLD_RULESET_VERSION,
    "event_ruleset": EVENT_RULESET_VERSION,
    "rng": RNG_VERSION,
    "metrics": METRIC_SCHEMA_VERSION,
    "reward": REWARD_VERSION,
    "q_algorithm": Q_LEARNING_VERSION,
    "q_encoding": Q_ENCODING_VERSION,
}


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def text_digest(path: Path) -> str:
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def core_tree() -> str:
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD:backend/src"], cwd=PROJECT, text=True
    ).strip()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_bytes())


def write_json(path: Path, data: dict[str, Any]) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as target:
        target.write(json.dumps(data, indent=2, allow_nan=False) + "\n")


def root_from(label: str) -> str:
    return str(int.from_bytes(sha256(label.encode("ascii")).digest()[:8], "big"))


def study_plan() -> tuple[dict[str, Any], TrainingPlan]:
    plan = read_json(PLAN)
    held_out = plan["held_out"]
    roots = held_out["roots"]
    expected = [
        root_from(f"{held_out['namespace']}/{index:02d}") for index in range(1, 31)
    ]
    train_roots, tuning = plan["training"]["roots"], plan["training"]["tuning_roots"]
    if roots != expected or held_out["replay_root"] != roots[0]:
        raise ValueError(
            "held-out roots or reproduction sample do not match the prespecification"
        )
    if set(roots) & set(plan["pilot_roots"]):
        raise ValueError("held-out roots overlap the development pilot")
    if plan["analysis"]["bootstrap"]["root"] in roots + train_roots + tuning:
        raise ValueError("analysis RNG overlaps an episode root")
    settings = plan["training"]
    training = TrainingPlan(
        **plan["world"],
        agents=AgentConfig(**plan["agents"]),
        seeds=SeedManifest(
            tuple(map(int, train_roots)),
            tuple(map(int, tuning)),
            tuple(map(int, roots)),
        ),
        learning=QLearningConfig(
            settings["alpha"], settings["gamma"], settings["epsilon_start"]
        ),
        epsilon_end=settings["epsilon_end"],
    )
    if plan["analysis"]["bootstrap"]["replicates"] != 10_000:
        raise ValueError("unexpected bootstrap budget")
    return plan, training


def provenance() -> BuildProvenance:
    tracked = [
        "backend/src",
        "backend/uv.lock",
        "research/run_evaluation.py",
        "research/run_pilot.py",
        "research/EVALUATION_PROTOCOL_V1.md",
        "research/evaluation-v1/plan.json",
        "research/evaluation-v1/freeze.json",
        "research/evaluation-v1/checkpoint.json",
    ]
    status = subprocess.check_output(
        ["git", "status", "--porcelain", "--", *tracked], cwd=PROJECT
    )
    if status:
        raise ValueError("commit the study inputs and runtime source before measuring")
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=PROJECT, text=True
    ).strip()
    return BuildProvenance.capture(
        source_revision=revision, dependency_lock_sha256=text_digest(LOCKFILE)
    )


def freeze(training: TrainingPlan) -> None:
    if FREEZE.exists() or CHECKPOINT.exists():
        raise FileExistsError("the v1 evaluation checkpoint is already frozen")
    build = provenance()
    result = train(training, provenance=build)
    with TemporaryDirectory(dir=STUDY) as temporary:
        tmp = Path(temporary)
        checkpoint_file = tmp / CHECKPOINT.name
        save_checkpoint(checkpoint_file, result.checkpoint)
        restored = load_checkpoint(checkpoint_file)
        if restored.table_bytes != result.checkpoint.table_bytes:
            raise RuntimeError("training checkpoint changed during save and reload")
        write_json(
            tmp / FREEZE.name,
            {
                "schema_version": 1,
                "plan_sha256": text_digest(PLAN),
                "protocol_sha256": text_digest(PROTOCOL),
                "runner_sha256": text_digest(Path(__file__)),
                "checkpoint_file_sha256": text_digest(checkpoint_file),
                "backend_tree": core_tree(),
                "trained_table_sha256": restored.table_sha256,
                "zero_table_sha256": sha256(
                    bytes(len(restored.table_bytes))
                ).hexdigest(),
                "provenance": asdict(build),
                "hardware": host_hardware(),
                "versions": VERSIONS,
                "episodes": [asdict(episode) for episode in result.episodes],
            },
        )
        checkpoint_file.replace(CHECKPOINT)
        (tmp / FREEZE.name).replace(FREEZE)
    print(
        f"Frozen {len(result.episodes)} training episodes, "
        f"table {restored.table_sha256}",
        flush=True,
    )


def frozen_checkpoint(training: TrainingPlan) -> TrainingCheckpoint:
    record = read_json(FREEZE)
    if (
        record["plan_sha256"],
        record["protocol_sha256"],
        record["runner_sha256"],
        record["checkpoint_file_sha256"],
        record["backend_tree"],
        record["provenance"]["dependency_lock_sha256"],
    ) != (
        text_digest(PLAN),
        text_digest(PROTOCOL),
        text_digest(Path(__file__)),
        text_digest(CHECKPOINT),
        core_tree(),
        text_digest(LOCKFILE),
    ):
        raise ValueError("the study or runtime inputs do not match the frozen digests")
    checkpoint = load_checkpoint(CHECKPOINT)
    if (
        checkpoint.plan != training
        or checkpoint.table_sha256 != record["trained_table_sha256"]
        or sha256(bytes(len(checkpoint.table_bytes))).hexdigest()
        != record["zero_table_sha256"]
    ):
        raise ValueError("the frozen training plan or table digest does not match")
    return checkpoint


def measure(
    plan: dict[str, Any],
    checkpoint: TrainingCheckpoint,
    scenario: str,
    seed: str,
    condition: str,
) -> dict[str, Any]:
    root = int(seed)
    if root not in checkpoint.plan.seeds.held_out:
        raise ValueError("case seed is outside the committed held-out manifest")
    events = tuple(
        ScheduledEvent(
            event["event_id"],
            EventKind(event["kind"]),
            event["trigger"],
            event["duration"],
            Multiplier(**event["regeneration"]),
        )
        for event in plan["scenarios"][scenario]
    )
    agents = checkpoint.plan.agents
    kind = (
        PolicyKind.Q_LEARNING
        if condition in ("untrained", "frozen")
        else PolicyKind(condition)
    )
    config = ExperimentConfig(
        WorldConfig(root_seed=root, **plan["world"]),
        agents,
        kind,
        events,
        snapshot_every=100,
    )
    table = None
    policy: RandomPolicy | HeuristicPolicy | QLearningPolicy
    if condition == "random":
        policy = RandomPolicy(root)
    elif condition == "heuristic":
        policy = HeuristicPolicy()
    elif condition == "frozen":
        policy = restore_learner(checkpoint, epsilon=0, frozen=True)
        table = checkpoint.table_bytes
    else:
        policy = restore_learner(checkpoint, epsilon=0, frozen=True)
        table = bytes(len(checkpoint.table_bytes))
        policy.import_table_bytes(table)

    started = perf_counter()
    simulation = Simulation.with_market(config.world, agents, events=config.events)
    initial = simulation.snapshot()
    episode = PolicyEpisode(
        simulation,
        policy,
        seed=root,
        reward=QLearningReward(agents.energy_cap),
        measure_rewards=True,
    )
    shock = (
        None
        if not events
        else ShockWindow(events[0].trigger, events[0].trigger + events[0].duration)
    )
    collector = MetricsCollector(
        initial, agents.duration, snapshot_every=config.snapshot_every, shock=shock
    )
    status, failure = "completed", None
    rows = []
    actions = sha256()
    try:
        while simulation.stop_reason is None:
            if perf_counter() - started > plan["case_timeout_seconds"]:
                status, failure = "timeout", "case_wall_budget"
                break
            tick = episode.step()
            rows.append(asdict(collector.record(tick, episode.last_rewards).metrics))
            actions.update(
                (
                    canonical_json(
                        [
                            (
                                action.agent_id,
                                action.intended.value,
                                action.executed.value,
                            )
                            for action in tick.outcomes
                        ]
                    )
                    + "\n"
                ).encode("ascii")
            )
    except (RuntimeError, ValueError, ArithmeticError) as exc:
        status, failure = "failed", type(exc).__name__

    if isinstance(policy, QLearningPolicy) and policy.export_table_bytes() != table:
        raise RuntimeError("a frozen case changed its input table")
    return {
        "scenario": scenario,
        "seed": seed,
        "condition": condition,
        "configuration": config.record(),
        "status": status,
        "failure": failure,
        "mode": "frozen_evaluation" if table is not None else "baseline_evaluation",
        "epsilon": 0 if table is not None else None,
        "table_sha256": sha256(table).hexdigest() if table is not None else None,
        "initial_state_sha256": state_digest(initial),
        "final_state_sha256": state_digest(simulation.snapshot()),
        "actions_sha256": actions.hexdigest(),
        "coverage": asdict(collector.coverage()),
        "metrics": rows,
        "wall_seconds": perf_counter() - started,
    }


def quantile(samples: list[int], thousandths: int) -> int:
    ordered = sorted(samples)
    return ordered[(len(ordered) * thousandths + 999) // 1000 - 1]


def scores(
    case: dict[str, Any], population: int, horizon: int
) -> dict[str, int | None]:
    rows = case["metrics"]
    coverage = case["coverage"]
    living = [row["survival"]["numerator"] for row in rows]
    if (
        [row["tick"] for row in rows] != list(range(len(rows)))
        or len(rows) != coverage["ticks_observed"]
        or any(row["survival"]["denominator"] != population for row in rows)
        or any(not 0 <= value <= population for value in living)
        or living != sorted(living, reverse=True)
    ):
        raise ValueError("inconsistent recorded ticks or population")
    if case["status"] != "completed":
        return {"horizon_survival": None, "mean_survival": None}
    terminal = coverage["terminal_reason"]
    if (
        not living
        or len(living) > horizon
        or (terminal == "extinction" and living[-1] != 0)
        or (terminal == "time_limit" and len(living) != horizon)
        or terminal not in ("extinction", "time_limit")
        or coverage["horizon_survival"]["numerator"] != living[-1]
    ):
        raise ValueError("invalid terminal survival coverage")
    return {"horizon_survival": living[-1], "mean_survival": sum(living)}


def summarize(path: Path, plan: dict[str, Any]) -> dict[str, Any]:
    population, horizon = plan["agents"]["population"], plan["agents"]["duration"]
    outcomes = {"horizon_survival": population, "mean_survival": population * horizon}
    cases = {}
    initial_states: dict[str, set[str]] = defaultdict(set)
    with gzip.open(path, "rt", encoding="utf-8") as raw:
        header = json.loads(next(raw))
        if header["plan_sha256"] != text_digest(PLAN) or header[
            "freeze_sha256"
        ] != text_digest(FREEZE):
            raise ValueError("raw data references a different plan or freeze record")
        freeze_record = read_json(FREEZE)
        for line in raw:
            case = json.loads(line)
            scenario, condition, seed = (
                case["scenario"],
                case["condition"],
                case["seed"],
            )
            key = (scenario, condition, seed)
            if key in cases:
                raise ValueError("duplicate held-out case")
            table_key = {
                "frozen": "trained_table_sha256",
                "untrained": "zero_table_sha256",
            }.get(condition)
            if case["table_sha256"] != (
                freeze_record[table_key] if table_key else None
            ):
                raise ValueError("case table identity differs from the freeze record")
            initial_states[seed].add(case["initial_state_sha256"])
            case_scores = scores(case, population, horizon)
            recovery = case["coverage"]["recovery"]
            cases[key] = {
                "scenario": scenario,
                "condition": condition,
                "seed": seed,
                "status": case["status"],
                "terminal_reason": case["coverage"]["terminal_reason"],
                "failure": case["failure"],
                "ticks_observed": len(case["metrics"]),
                "recovery": recovery,
                "scores": case_scores,
            }

    roots = plan["held_out"]["roots"]
    expected = {
        (scenario, condition, seed)
        for scenario in plan["scenarios"]
        for condition in plan["conditions"]
        for seed in roots
    }
    if cases.keys() != expected or any(
        len(states) != 1 for states in initial_states.values()
    ):
        raise ValueError("missing cases or mismatched initial states")
    groups, contrasts = [], []
    bootstrap = plan["analysis"]["bootstrap"]
    for scenario in plan["scenarios"]:
        for condition in plan["conditions"]:
            group = [cases[scenario, condition, seed] for seed in roots]
            descriptive = {}
            for metric, denominator in outcomes.items():
                values = [
                    case["scores"][metric]
                    for case in group
                    if case["scores"][metric] is not None
                ]
                descriptive[metric] = {"count": len(values)}
                if values:
                    descriptive[metric].update(
                        {
                            "mean": sum(values) / (len(values) * denominator),
                            "median": median(values) / denominator,
                            "q25": quantile(values, 250) / denominator,
                            "q75": quantile(values, 750) / denominator,
                            "minimum": min(values) / denominator,
                            "maximum": max(values) / denominator,
                        }
                    )
            recovered = [
                case["recovery"]["ticks"]
                for case in group
                if case["status"] == "completed"
                and case["recovery"]["ticks"] is not None
            ]
            groups.append(
                {
                    "scenario": scenario,
                    "condition": condition,
                    "outcomes": descriptive,
                    "statuses": dict(Counter(case["status"] for case in group)),
                    "terminal_reasons": dict(
                        Counter(
                            case["terminal_reason"] or "unobserved" for case in group
                        )
                    ),
                    "recovery_counts": dict(
                        Counter(
                            (case["recovery"]["undefined_reason"] or "recovered")
                            if case["status"] == "completed"
                            else "run_incomplete"
                            for case in group
                        )
                    ),
                    "recovery_median_ticks": median(recovered) if recovered else None,
                }
            )

        for comparison in plan["analysis"]["comparisons"]:
            for metric, denominator in outcomes.items():
                pairs = []
                for seed in roots:
                    a = cases[scenario, comparison["candidate"], seed]["scores"][metric]
                    b = cases[scenario, comparison["reference"], seed]["scores"][metric]
                    pairs.append(
                        {
                            "seed": seed,
                            "candidate": a,
                            "reference": b,
                            "difference": None if a is None or b is None else a - b,
                        }
                    )
                differences = [
                    pair["difference"]
                    for pair in pairs
                    if pair["difference"] is not None
                ]
                count = len(differences)
                interval = None
                if count >= 2:
                    rng = Random(int(bootstrap["root"]))
                    sums = [
                        sum(rng.choices(differences, k=count))
                        for _ in range(bootstrap["replicates"])
                    ]
                    interval = [
                        quantile(sums, level) / (count * denominator)
                        for level in (25, 975)
                    ]
                contrasts.append(
                    {
                        "scenario": scenario,
                        **comparison,
                        "outcome": metric,
                        "denominator": denominator,
                        "complete_pairs": count,
                        "missing_roots": [
                            pair["seed"] for pair in pairs if pair["difference"] is None
                        ],
                        "mean_difference": sum(differences) / (count * denominator)
                        if count
                        else None,
                        "bootstrap_interval": interval,
                        "pairs": pairs,
                    }
                )
    return {
        "schema_version": 1,
        "raw_sha256": digest(path),
        "provenance": header,
        "outcome_denominators": outcomes,
        "groups": groups,
        "contrasts": contrasts,
        "cases": list(cases.values()),
    }


def execute(plan: dict[str, Any], checkpoint: TrainingCheckpoint, output: Path) -> None:
    if (output / RAW_NAME).exists() or (output / SUMMARY_NAME).exists():
        raise FileExistsError("the output already contains evaluation results")
    build = provenance()
    output.mkdir(parents=True, exist_ok=True)
    header = {
        "schema_version": 1,
        "plan_sha256": text_digest(PLAN),
        "freeze_sha256": text_digest(FREEZE),
        "backend_tree": core_tree(),
        "build": asdict(build),
        "tracked_source_dirty": False,
        "hardware": host_hardware(),
        "versions": VERSIONS,
    }
    with TemporaryDirectory(dir=output) as temporary:
        tmp = Path(temporary)
        with (
            (tmp / RAW_NAME).open("xb") as compressed,
            gzip.GzipFile(
                filename="", fileobj=compressed, mode="wb", mtime=0, compresslevel=6
            ) as raw,
        ):
            raw.write((canonical_json(header) + "\n").encode("ascii"))
            for scenario in plan["scenarios"]:
                for seed in plan["held_out"]["roots"]:
                    for condition in plan["conditions"]:
                        case = measure(plan, checkpoint, scenario, seed, condition)
                        raw.write(
                            (
                                json.dumps(
                                    case,
                                    ensure_ascii=True,
                                    allow_nan=False,
                                    separators=(",", ":"),
                                )
                                + "\n"
                            ).encode("ascii")
                        )
                print(
                    f"Recorded {scenario} ({len(plan['held_out']['roots'])} roots)",
                    flush=True,
                )
        summary = summarize(tmp / RAW_NAME, plan)
        write_json(tmp / SUMMARY_NAME, summary)
        (tmp / RAW_NAME).replace(output / RAW_NAME)
        (tmp / SUMMARY_NAME).replace(output / SUMMARY_NAME)
    print(
        f"Wrote {len(summary['cases'])} held-out cases "
        f"and {len(summary['contrasts'])} paired contrasts",
        flush=True,
    )


def replay(plan: dict[str, Any], checkpoint: TrainingCheckpoint, output: Path) -> None:
    seed = plan["held_out"]["replay_root"]
    with gzip.open(output / RAW_NAME, "rt", encoding="utf-8") as raw:
        next(raw)
        cases = [case for line in raw if (case := json.loads(line))["seed"] == seed]
    if len(cases) != len(plan["scenarios"]) * len(plan["conditions"]):
        raise ValueError("reproduction sample does not have all planned conditions")
    for original in cases:
        repeated = measure(
            plan, checkpoint, original["scenario"], seed, original["condition"]
        )
        original.pop("wall_seconds")
        repeated.pop("wall_seconds")
        if canonical_json(repeated) != canonical_json(original):
            raise ValueError(
                f"replay mismatch for {original['scenario']} / {original['condition']}"
            )
    print(f"Reproduced all {len(cases)} cases for held-out root {seed}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=("check-plan", "freeze", "run", "verify", "replay")
    )
    parser.add_argument("--out", type=Path, default=STUDY)
    args = parser.parse_args()
    plan, training = study_plan()
    if args.command == "check-plan":
        print(f"Validated seed separation for {len(training.seeds.held_out)} roots")
    elif args.command == "freeze":
        freeze(training)
    else:
        checkpoint = frozen_checkpoint(training)
        if args.command == "run":
            execute(plan, checkpoint, args.out)
        elif args.command == "verify":
            if summarize(args.out / RAW_NAME, plan) != read_json(
                args.out / SUMMARY_NAME
            ):
                raise ValueError("recomputed summaries differ from the published data")
            print("Verified raw data, coverage, paired effects and bootstrap intervals")
        else:
            replay(plan, checkpoint, args.out)


if __name__ == "__main__":
    main()
