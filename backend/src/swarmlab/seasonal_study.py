"""Run the prespecified SL-028 headless seasonal regrowth comparison."""

import argparse
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from statistics import mean

from .simulation.agents import AgentConfig
from .simulation.baselines import BASELINE_POLICY_VERSION, HeuristicPolicy
from .simulation.checkpoints import BuildProvenance
from .simulation.episode import PolicyEpisode
from .simulation.randomness import RNG_VERSION
from .simulation.regrowth_metrics import RegrowthReading
from .simulation.reporting import canonical_json, state_digest
from .simulation.scheduler import Simulation
from .simulation.world import SEASONAL_WORLD_RULESET_VERSION, WorldConfig

AGENTS = AgentConfig(population=20, duration=200)
MECHANISM_METRICS = (
    "food_regenerated",
    "west_stock",
    "east_stock",
    "local_food_share",
    "moves_per_100",
    "missed_meal_share",
)


@dataclass(frozen=True, slots=True)
class TickReading(RegrowthReading):
    tick: int
    food_regenerated: int


def evaluation_seeds() -> list[int]:
    return [
        int.from_bytes(
            sha256(
                f"SwarmLab/SL-028/seasonal-v2/evaluation/{i:02d}".encode("ascii")
            ).digest()[:8],
            "big",
        )
        for i in range(1, 31)
    ]


def run_arm(root: int, *, seasonal: bool) -> tuple[str, list[TickReading], str, float]:
    world = WorldConfig(
        12, 12, root, ruleset=SEASONAL_WORLD_RULESET_VERSION, seasonal_regrowth=seasonal
    )
    simulation = Simulation.with_market(world, AGENTS)
    episode = PolicyEpisode(
        simulation, HeuristicPolicy(), seed=root, measure_seasonal_exposure=True
    )
    initial = state_digest(simulation.snapshot())
    rows: list[TickReading] = []
    while simulation.stop_reason is None:
        result = episode.step()
        reading = episode.last_regrowth
        assert reading is not None
        rows.append(
            TickReading(
                reading.decisions,
                reading.local_food,
                reading.moves,
                reading.low_energy,
                reading.missed_meals,
                reading.west_stock,
                reading.east_stock,
                result.tick,
                result.food_regenerated,
            )
        )

    final = simulation.snapshot()
    return (
        initial,
        rows,
        simulation.stop_reason.value,
        sum(agent.alive for agent in final.agents) / AGENTS.population,
    )


def mechanism(rows: list[TickReading]) -> dict[str, float | int | None]:
    decisions = sum(row.decisions for row in rows)
    low_energy = sum(row.low_energy for row in rows)
    return {
        "observed_ticks": len(rows),
        "decisions": decisions,
        "low_energy_decisions": low_energy,
        "food_regenerated": sum(row.food_regenerated for row in rows),
        "west_stock": mean(row.west_stock for row in rows),
        "east_stock": mean(row.east_stock for row in rows),
        "local_food_share": sum(row.local_food for row in rows) / decisions,
        "moves_per_100": 100 * sum(row.moves for row in rows) / decisions,
        "missed_meal_share": sum(row.missed_meals for row in rows) / low_energy
        if low_energy
        else None,
    }


def differences(values: list[float]) -> dict[str, float | int | None]:
    return {
        "paired_count": len(values),
        "mean": mean(values) if values else None,
        "min": min(values, default=None),
        "max": max(values, default=None),
    }


def source_digest() -> str:
    source = Path(__file__).resolve().parent
    digest = sha256()
    for path in sorted(source.rglob("*.py")):
        digest.update(path.relative_to(source).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
        digest.update(b"\0")
    return digest.hexdigest()


def run_study(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=False)
    mechanism_pairs = []
    survival_pairs = []
    survival_deltas: list[float] = []
    failures = []
    mechanism_deltas: dict[str, list[float]] = {
        metric: [] for metric in MECHANISM_METRICS
    }
    seeds = evaluation_seeds()
    lock = Path(__file__).resolve().parents[2] / "uv.lock"
    lock_sha = sha256(lock.read_bytes()).hexdigest() if lock.is_file() else None
    manifest = {
        "protocol": "SL-028-seasonal-v2",
        "seeds": [str(seed) for seed in seeds],
        "world": {"width": 12, "height": 12, "ruleset": SEASONAL_WORLD_RULESET_VERSION},
        "agents": asdict(AGENTS),
        "events": [],
        "conditions": {
            "constant": {"seasonal_regrowth": False},
            "seasonal": {"seasonal_regrowth": True},
        },
        "policy": {"id": "heuristic", "version": BASELINE_POLICY_VERSION},
        "rng_version": RNG_VERSION,
        "source_sha256": source_digest(),
        "runtime": asdict(BuildProvenance.capture(dependency_lock_sha256=lock_sha)),
    }
    (out / "manifest.json").write_text(
        canonical_json(manifest) + "\n", encoding="utf-8"
    )
    with (out / "ticks.jsonl").open("x", encoding="utf-8") as raw:
        for seed in seeds:
            arms = {}
            for seasonal in (False, True):
                condition = "seasonal" if seasonal else "constant"
                try:
                    initial, rows, terminal, survival = run_arm(seed, seasonal=seasonal)
                except (ValueError, RuntimeError) as error:
                    failures.append(
                        {
                            "seed": str(seed),
                            "condition": condition,
                            "reason": str(error),
                        }
                    )
                    continue
                arms[condition] = (initial, mechanism(rows), terminal, survival)
                for row in rows:
                    raw.write(
                        canonical_json(
                            {"seed": str(seed), "condition": condition, **asdict(row)}
                        )
                        + "\n"
                    )
            if len(arms) != 2:
                continue
            first, control, first_stop, first_survival = arms["constant"]
            second, treatment, second_stop, second_survival = arms["seasonal"]
            if first != second:
                failures.append({"seed": str(seed), "reason": "initial-state mismatch"})
                continue
            delta = {}
            for metric in MECHANISM_METRICS:
                before, after = control[metric], treatment[metric]
                difference = (
                    after - before if before is not None and after is not None else None
                )
                delta[metric] = difference
                if difference is not None:
                    mechanism_deltas[metric].append(difference)
            mechanism_pairs.append(
                {
                    "seed": str(seed),
                    "initial_sha256": first,
                    "constant": control,
                    "seasonal": treatment,
                    "difference": delta,
                }
            )
            survival_deltas.append(second_survival - first_survival)
            survival_pairs.append(
                {
                    "seed": str(seed),
                    "constant": first_survival,
                    "seasonal": second_survival,
                    "difference": second_survival - first_survival,
                    "terminal_reasons": [first_stop, second_stop],
                }
            )
    (out / "mechanism.json").write_text(
        canonical_json(
            {
                "pairs": mechanism_pairs,
                "failures": failures,
                "summary": {
                    metric: differences(values)
                    for metric, values in mechanism_deltas.items()
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (out / "survival.json").write_text(
        canonical_json(
            {
                "pairs": survival_pairs,
                "summary": differences(survival_deltas),
            }
        )
        + "\n",
        encoding="utf-8",
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, required=True, help="a new output directory"
    )
    args = parser.parse_args(argv)
    try:
        run_study(args.out)
    except FileExistsError:
        parser.error("output directory already exists")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
