"""Decision-time food exposure and committed behavior in world ruleset v2."""

from collections.abc import Mapping
from dataclasses import dataclass

from .agents import Action, move_destination
from .policy import Observation
from .scheduler import Snapshot, TickResult


@dataclass(frozen=True, slots=True)
class RegrowthReading:
    decisions: int
    local_food: int
    moves: int
    low_energy: int
    missed_meals: int
    west_stock: int
    east_stock: int


def measure_regrowth(
    snapshot: Snapshot, observations: Mapping[int, Observation], result: TickResult
) -> RegrowthReading:
    """Measure the food presented for decisions and the actions actually executed."""
    west_stock = east_stock = 0
    for (x, _), stock in snapshot.world.patches.items():
        if x < snapshot.world.config.width // 2:
            west_stock += stock
        else:
            east_stock += stock
    low_energy = {
        agent_id
        for agent_id, observation in observations.items()
        if observation.agent.energy <= 50
    }
    return RegrowthReading(
        decisions=len(observations),
        local_food=sum(
            bool(
                observation.food_here
                or any(neighbor.food for neighbor in observation.neighbors)
            )
            for observation in observations.values()
        ),
        moves=sum(
            move_destination((0, 0), outcome.executed) is not None
            for outcome in result.outcomes
        ),
        low_energy=len(low_energy),
        missed_meals=sum(
            outcome.agent_id in low_energy and outcome.executed is not Action.EAT
            for outcome in result.outcomes
        ),
        west_stock=west_stock,
        east_stock=east_stock,
    )
