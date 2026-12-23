"""Run and report reproducible headless market baselines."""

import argparse
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from hashlib import sha256
from importlib.metadata import version
from platform import python_version

from .simulation.agents import Action, AgentConfig
from .simulation.baselines import (
    BASELINE_POLICY_VERSION,
    BaselinePolicy,
    HeuristicPolicy,
    RandomPolicy,
)
from .simulation.episode import PolicyEpisode
from .simulation.ledger import LEDGER_SCHEMA_VERSION, LedgerEntry
from .simulation.policy import Policy
from .simulation.randomness import MAX_ROOT_SEED, RNG_VERSION
from .simulation.reporting import canonical_json, state_digest, state_record
from .simulation.scheduler import Simulation
from .simulation.world import (
    TRAVEL_WORLD_RULESET_VERSION,
    WORLD_RULESET_VERSION,
    WorldConfig,
)

REPORT_SCHEMA_VERSION = 1


def run_baseline(
    policy: BaselinePolicy, world: WorldConfig, agents: AgentConfig
) -> dict[str, object]:
    """Run an episode and summarize its committed state and exact ledger sequence."""
    selector: Policy = (
        RandomPolicy(world.root_seed)
        if policy is BaselinePolicy.RANDOM
        else HeuristicPolicy()
    )
    simulation = Simulation.with_market(world, agents)
    episode = PolicyEpisode(simulation, selector, seed=world.root_seed)
    initial_state_hash = state_digest(simulation.snapshot())
    ledger_hash = sha256(_ledger_bytes(simulation.initial_ledger))
    ledger_count = len(simulation.initial_ledger)
    action_counts: Counter[Action] = Counter()
    food_regenerated = 0
    conflicts = 0

    while simulation.stop_reason is None:
        tick = episode.step()
        ledger_hash.update(_ledger_bytes(tick.ledger))
        ledger_count += len(tick.ledger)
        food_regenerated += tick.food_regenerated
        action_counts.update(outcome.executed for outcome in tick.outcomes)
        conflicts += sum(
            outcome.conflict_reason is not None for outcome in tick.outcomes
        )

    final = simulation.snapshot()
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "versions": {
            "world_ruleset": world.ruleset,
            "rng": RNG_VERSION,
            "policy": BASELINE_POLICY_VERSION,
            "ledger": LEDGER_SCHEMA_VERSION,
            "swarmlab": version("swarmlab"),
            "python": python_version(),
        },
        "config": {
            "world": {
                "width": world.width,
                "height": world.height,
                "root_seed": str(world.root_seed),
                **(
                    {"movement_energy_cost": world.movement_energy_cost}
                    if world.ruleset == TRAVEL_WORLD_RULESET_VERSION
                    else {}
                ),
                **(
                    {"seasonal_regrowth": world.seasonal_regrowth}
                    if world.ruleset != WORLD_RULESET_VERSION
                    else {}
                ),
            },
            "agents": asdict(agents),
            "policy": policy.value,
        },
        "initial_state_sha256": initial_state_hash,
        "final_state": state_record(final),
        "stop_reason": simulation.stop_reason,
        "measurements": {
            "ticks_executed": final.tick,
            "surviving_agents": sum(agent.alive for agent in final.agents),
            "food_regenerated": food_regenerated,
            "executed_actions": {
                action.value: action_counts[action] for action in Action
            },
            "conflicts": conflicts,
        },
        "ledger": {"entry_count": ledger_count, "sha256": ledger_hash.hexdigest()},
    }


def _ledger_bytes(entries: tuple[LedgerEntry, ...]) -> bytes:
    return "".join(canonical_json(asdict(entry)) + "\n" for entry in entries).encode(
        "ascii"
    )


def _unsigned_seed(value: str) -> int:
    message = "seed must be a decimal integer from 0 to 18446744073709551615"
    if not value.isascii() or not value.isdecimal():
        raise argparse.ArgumentTypeError(message)
    digits = value.lstrip("0") or "0"
    if len(digits) > 20 or (seed := int(digits)) > MAX_ROOT_SEED:
        raise argparse.ArgumentTypeError(message)
    return seed


def main(argv: Sequence[str] | None = None) -> int:
    world_defaults = WorldConfig()
    agent_defaults = AgentConfig()
    parser = argparse.ArgumentParser(
        prog="swarmlab",
        description="Run a seeded SwarmLab baseline headlessly.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--policy",
        choices=[p.value for p in BaselinePolicy],
        default="random",
        help="policy to run for every agent",
    )
    parser.add_argument(
        "--seed",
        type=_unsigned_seed,
        default=world_defaults.root_seed,
        help="unsigned 64-bit decimal root seed",
    )
    parser.add_argument(
        "--width", type=int, default=world_defaults.width, help="grid columns"
    )
    parser.add_argument(
        "--height", type=int, default=world_defaults.height, help="grid rows"
    )
    parser.add_argument(
        "--population",
        type=int,
        default=agent_defaults.population,
        help="starting agent count",
    )
    parser.add_argument(
        "--ticks", type=int, default=agent_defaults.duration, help="maximum ticks"
    )
    parser.add_argument(
        "--energy-cap",
        type=int,
        default=agent_defaults.energy_cap,
        help="maximum agent energy",
    )
    parser.add_argument(
        "--initial-energy",
        type=int,
        default=agent_defaults.initial_energy,
        help="starting energy per agent",
    )
    parser.add_argument(
        "--initial-money",
        type=int,
        default=agent_defaults.initial_money,
        help="starting credits per agent",
    )
    args = parser.parse_args(argv)

    try:
        world = WorldConfig(width=args.width, height=args.height, root_seed=args.seed)
        agents = AgentConfig(
            population=args.population,
            duration=args.ticks,
            energy_cap=args.energy_cap,
            initial_energy=args.initial_energy,
            initial_money=args.initial_money,
        )
    except ValueError as exc:
        parser.error(str(exc))

    print(canonical_json(run_baseline(BaselinePolicy(args.policy), world, agents)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
