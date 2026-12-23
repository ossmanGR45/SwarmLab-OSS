"""Run or replay the bounded development-only SL-012 pilot."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

from swarmlab.simulation.agents import AgentConfig
from swarmlab.simulation.baselines import HeuristicPolicy, RandomPolicy
from swarmlab.simulation.checkpoints import (
    BuildProvenance,
    SeedManifest,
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
from swarmlab.simulation.q_learning import Q_LEARNING_VERSION, QLearningPolicy
from swarmlab.simulation.randomness import RNG_VERSION
from swarmlab.simulation.reporting import state_digest
from swarmlab.simulation.rewards import REWARD_VERSION, QLearningReward
from swarmlab.simulation.scheduler import Simulation
from swarmlab.simulation.training import train
from swarmlab.simulation.world import WORLD_RULESET_VERSION, WorldConfig

PAIR_SEEDS = (101, 102, 103)
TRAINING_SEEDS = (1001, 1002, 1003, 1004)
CONDITIONS = ("random", "heuristic", "untrained", "frozen")
PROFILES = ((50, 201), (50, 202), (100, 201), (100, 202), (500, 201))
PILOT_EVENTS = (
    ScheduledEvent("pilot-drought", EventKind.SCARCITY, 30, 10, Multiplier(0)),
)
TICK_COLUMNS = (
    "tick",
    "living",
    "cohort",
    "living_energy",
    "energy_denominator",
    "median_wealth",
    "gini",
    "trade_food",
    "trade_credits",
    "regenerated_food",
    "consumed_food",
    "available_food",
    "reward_sum",
    "reward_denominator",
)


def peak_rss() -> tuple[int, str]:
    if sys.platform != "win32":
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak * (1 if sys.platform == "darwin" else 1024), "getrusage.ru_maxrss"

    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("page_fault_count", wintypes.DWORD),
            ("peak_working_set", ctypes.c_size_t),
            ("other", ctypes.c_size_t * 7),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    measure = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
    measure.argtypes = (wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
    measure.restype = wintypes.BOOL
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not measure(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return int(counters.peak_working_set), "Windows PeakWorkingSetSize"


def host_hardware() -> dict:
    model = platform.processor() or platform.machine()
    total_memory = None
    if sys.platform == "win32":
        import ctypes
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        ) as key:
            model = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("length", ctypes.c_uint32),
                ("load", ctypes.c_uint32),
                ("total_physical", ctypes.c_uint64),
                ("other", ctypes.c_uint64 * 6),
            ]

        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        if ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(status)):
            total_memory = int(status.total_physical)
    elif hasattr(os, "sysconf") and "SC_PHYS_PAGES" in os.sysconf_names:
        total_memory = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    return {
        "cpu_model": model,
        "logical_cpus": os.cpu_count(),
        "total_memory_bytes": total_memory,
    }


def measure(args: argparse.Namespace) -> dict:
    checkpoint = (
        load_checkpoint(args.checkpoint) if args.condition == "frozen" else None
    )
    policy: RandomPolicy | HeuristicPolicy | QLearningPolicy
    if args.condition == "random":
        policy = RandomPolicy(args.seed)
    elif args.condition == "heuristic":
        policy = HeuristicPolicy()
    else:
        policy = QLearningPolicy(args.population, frozen=True)
        if checkpoint is not None:
            if args.seed not in checkpoint.plan.seeds.held_out:
                raise ValueError(
                    "pilot evaluation seed not declared in the development manifest"
                )
            policy.import_table_bytes(checkpoint.table_bytes)

    paired = args.population == 10
    world = (
        WorldConfig(10, 11, args.seed) if paired else WorldConfig(root_seed=args.seed)
    )
    agents = AgentConfig(population=args.population, duration=100 if paired else 1000)
    events = PILOT_EVENTS if paired else ()
    table_before = (
        policy.export_table_bytes() if isinstance(policy, QLearningPolicy) else None
    )
    started = perf_counter()
    simulation = Simulation.with_market(world, agents, events=events)
    episode = PolicyEpisode(
        simulation,
        policy,
        seed=args.seed,
        reward=QLearningReward(agents.energy_cap),
        measure_rewards=True,
    )
    collector = MetricsCollector(
        simulation.snapshot(),
        agents.duration,
        snapshot_every=100,
        shock=ShockWindow(30, 40) if paired else None,
    )
    initial_digest = state_digest(collector.initial)
    rows = []
    while simulation.stop_reason is None:
        sample = collector.record(episode.step(), episode.last_rewards)
        values = sample.metrics
        if paired:
            rows.append(
                (
                    values.tick,
                    values.survival.numerator,
                    values.survival.denominator,
                    values.mean_energy.numerator,
                    values.mean_energy.denominator,
                    values.median_wealth,
                    values.gini,
                    values.trade_food,
                    values.trade_credits,
                    values.food_regenerated,
                    values.resource_efficiency.numerator,
                    values.resource_efficiency.denominator,
                    values.cumulative_reward.numerator,
                    values.cumulative_reward.denominator,
                )
            )
    wall = perf_counter() - started
    peak, method = peak_rss()
    if (
        isinstance(policy, QLearningPolicy)
        and policy.export_table_bytes() != table_before
    ):
        raise RuntimeError("frozen pilot changed a Q table")
    coverage = collector.coverage()
    return {
        "condition": args.condition,
        "seed": str(args.seed),
        "population": args.population,
        "initial_state_sha256": initial_digest,
        "agent_config": asdict(agents),
        "width": world.width,
        "height": world.height,
        "events": [asdict(event) for event in events],
        "table_sha256": None
        if table_before is None
        else hashlib.sha256(table_before).hexdigest(),
        "wall_seconds": wall,
        "peak_rss_bytes": peak,
        "peak_rss_method": method,
        "ticks_per_second": coverage.ticks_observed / wall,
        "coverage": asdict(coverage),
        "final_reward_components": [
            asdict(component) for component in values.reward_components
        ],
        "rows": rows,
    }


def run_child(condition: str, seed: int, population: int, path: Path) -> dict:
    command = [
        sys.executable,
        __file__,
        "--case",
        condition,
        "--seed",
        str(seed),
        "--population",
        str(population),
        "--checkpoint",
        str(path),
    ]
    try:
        run = subprocess.run(command, capture_output=True, timeout=120, check=True)
        return json.loads(run.stdout)
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as exc:
        return {
            "condition": condition,
            "seed": str(seed),
            "population": population,
            "failure": "timeout"
            if isinstance(exc, subprocess.TimeoutExpired)
            else exc.stderr.decode("utf-8", errors="replace").splitlines()[-1]
            if exc.stderr
            else "process_failed",
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("research/pilot-v1.json"))
    parser.add_argument("--pair-seed", type=int, choices=PAIR_SEEDS)
    parser.add_argument(
        "--case", dest="condition", choices=CONDITIONS, help=argparse.SUPPRESS
    )
    parser.add_argument("--seed", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--population", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--checkpoint", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.condition is not None:
        print(json.dumps(measure(args), separators=(",", ":"), allow_nan=False))
        return 0

    lock_hash = hashlib.sha256(Path("backend/uv.lock").read_bytes()).hexdigest()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    dirty = bool(
        subprocess.check_output(
            [
                "git",
                "status",
                "--porcelain",
                "--",
                "backend/src",
                "research/run_pilot.py",
            ]
        )
    )
    provenance = BuildProvenance.capture(
        source_revision=revision, dependency_lock_sha256=lock_hash
    )
    seeds = (args.pair_seed,) if args.pair_seed is not None else PAIR_SEEDS
    plan = TrainingPlan(
        width=10,
        height=11,
        agents=AgentConfig(population=10, duration=100),
        seeds=SeedManifest(training=TRAINING_SEEDS, held_out=PAIR_SEEDS),
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent) as temporary:
        checkpoint_path = Path(temporary) / "checkpoint.json"
        trained = train(plan, provenance=provenance)
        save_checkpoint(checkpoint_path, trained.checkpoint)
        cases = [
            run_child(policy, seed, 10, checkpoint_path)
            for seed in seeds
            for policy in CONDITIONS
        ]
        if args.pair_seed is None:
            cases.extend(
                run_child("heuristic", seed, population, checkpoint_path)
                for population, seed in PROFILES
            )
    report = {
        "schema_version": 1,
        "purpose": "development-only pilot",
        "versions": {
            "algorithm": Q_LEARNING_VERSION,
            "event": EVENT_RULESET_VERSION,
            "metrics": METRIC_SCHEMA_VERSION,
            "reward": REWARD_VERSION,
            "rng": RNG_VERSION,
            "world": WORLD_RULESET_VERSION,
        },
        "provenance": asdict(provenance),
        "source_dirty": dirty,
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "hardware": host_hardware(),
        "training_roots": list(map(str, TRAINING_SEEDS)),
        "development_evaluation_roots": list(map(str, seeds)),
        "checkpoint_sha256": trained.checkpoint.table_sha256,
        "learning_parameters": asdict(plan.learning),
        "epsilon_schedule": plan.epsilon_schedule(),
        "tick_columns": TICK_COLUMNS,
        "training": [asdict(episode) for episode in trained.episodes],
        "cases": cases,
    }
    args.out.write_text(
        json.dumps(report, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
        + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {args.out} ({len(cases)} cases)")
    return 1 if any("failure" in case for case in cases) else 0


if __name__ == "__main__":
    raise SystemExit(main())
