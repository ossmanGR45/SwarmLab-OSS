"""Agent state and the stable action IDs in world ruleset v1."""

from dataclasses import dataclass
from enum import StrEnum

from .randomness import make_rng
from .world import Coordinate, WorldConfig


class Action(StrEnum):
    MOVE_NORTH = "move_north"
    MOVE_EAST = "move_east"
    MOVE_SOUTH = "move_south"
    MOVE_WEST = "move_west"
    HARVEST = "harvest"
    EAT = "eat"
    WORK = "work"
    BUY = "buy"
    SELL = "sell"
    REST = "rest"
    WAIT = "wait"


_MOVE_OFFSETS = {
    Action.MOVE_NORTH: (0, -1),
    Action.MOVE_EAST: (1, 0),
    Action.MOVE_SOUTH: (0, 1),
    Action.MOVE_WEST: (-1, 0),
}


def move_destination(position: Coordinate, action: Action) -> Coordinate | None:
    offset = _MOVE_OFFSETS.get(action)
    if offset is None:
        return None
    x, y = position
    dx, dy = offset
    return x + dx, y + dy


@dataclass(frozen=True, slots=True)
class AgentConfig:
    population: int = 50
    duration: int = 1000
    energy_cap: int = 100
    initial_energy: int = 100
    initial_money: int = 50

    def __post_init__(self) -> None:
        if type(self.population) is not int or not 10 <= self.population <= 500:
            raise ValueError("population must be an integer between 10 and 500")
        if type(self.duration) is not int or not 100 <= self.duration <= 10_000:
            raise ValueError("duration must be an integer between 100 and 10000")
        if type(self.energy_cap) is not int or self.energy_cap < 1:
            raise ValueError("energy_cap must be a positive integer")
        if (
            type(self.initial_energy) is not int
            or not 1 <= self.initial_energy <= self.energy_cap
        ):
            raise ValueError("initial_energy must be an integer from 1 to energy_cap")
        if type(self.initial_money) is not int or self.initial_money < 0:
            raise ValueError("initial_money must be a nonnegative integer")


@dataclass(frozen=True, slots=True)
class AgentState:
    id: int
    position: Coordinate
    energy: int
    money: int
    food: int = 0
    food_capacity: int = 10
    age: int = 0
    policy_type: str | None = None
    cumulative_reward: float = 0.0
    action_count: int = 0

    @property
    def alive(self) -> bool:
        return self.energy > 0


def spawn_agents(world: WorldConfig, config: AgentConfig) -> tuple[AgentState, ...]:
    rng = make_rng(world.root_seed, "agents.spawn")
    agents = []
    for agent_id in range(config.population):
        cell = rng.randrange(world.width * world.height)
        agents.append(
            AgentState(
                id=agent_id,
                position=(cell % world.width, cell // world.width),
                energy=config.initial_energy,
                money=config.initial_money,
            )
        )
    return tuple(agents)
