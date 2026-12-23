"""Immutable decision inputs and the policy interface v1."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from .agents import Action, AgentState, move_destination
from .economy import MarketState
from .world import Coordinate, WorldView

POLICY_INTERFACE_VERSION = 1

type ActionMask = tuple[Action, ...]
type PolicyValue = (
    None
    | bool
    | int
    | float
    | str
    | tuple[PolicyValue, ...]
    | Mapping[str, PolicyValue]
)
type PolicyState = Mapping[str, PolicyValue]


@dataclass(frozen=True, slots=True)
class Neighbor:
    action: Action
    position: Coordinate
    food: int


@dataclass(frozen=True, slots=True)
class Observation:
    tick: int
    agent: AgentState
    food_here: int
    neighbors: tuple[Neighbor, ...]
    market_position: Coordinate
    market: MarketState | None


def observe(
    tick: int, agent: AgentState, world: WorldView, market: MarketState | None
) -> Observation:
    neighbors = []
    for action in Action:
        position = move_destination(agent.position, action)
        if position is not None and world.config.contains(position):
            neighbors.append(Neighbor(action, position, world.patches.get(position, 0)))
    return Observation(
        tick,
        agent,
        world.patches.get(agent.position, 0),
        tuple(neighbors),
        world.config.market_position,
        market,
    )


class TerminalReason(StrEnum):
    DEATH = "death"
    TIME_LIMIT = "time_limit"


@dataclass(frozen=True, slots=True)
class RewardComponent:
    name: str
    value: float


@dataclass(frozen=True, slots=True)
class Transition:
    observation: Observation
    legal_actions: ActionMask
    intended: Action
    executed: Action
    conflict_reason: str | None
    reward_components: tuple[RewardComponent, ...]
    next_observation: Observation | None = None
    next_legal_actions: ActionMask = ()
    terminal_reason: TerminalReason | None = None


class Policy(Protocol):
    """An episode decision maker that owns its RNG and learned state."""

    def reset(self, seed: int) -> None:
        """Reset episode state and reseed while preserving learned state."""
        ...

    def act(self, observation: Observation, legal_actions: ActionMask) -> Action:
        """Choose one action from the legal mask."""
        ...

    def learn(self, transition: Transition) -> None:
        """Receive a complete transition when learning is enabled."""
        ...

    def export_state(self) -> PolicyState:
        """Return a data-only snapshot of learned state."""
        ...

    def import_state(self, state: PolicyState) -> None:
        """Validate and restore learned state."""
        ...
