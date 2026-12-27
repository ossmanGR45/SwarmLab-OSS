"""Random and fixed heuristic selectors for the headless baseline."""

from enum import StrEnum
from random import Random

from .agents import Action, AgentState
from .policy import ActionMask, Observation, PolicyState, Transition, observe
from .randomness import make_rng
from .scheduler import Snapshot
from .world import manhattan_distance

BASELINE_POLICY_VERSION = 1


class BaselinePolicy(StrEnum):
    RANDOM = "random"
    HEURISTIC = "heuristic"


class _StatelessBaseline:
    def learn(self, transition: Transition) -> None:
        return None

    def export_state(self) -> PolicyState:
        return {}

    def import_state(self, state: PolicyState) -> None:
        if state:
            raise ValueError("baseline policy has no learned state")


class RandomPolicy(_StatelessBaseline):
    """Sample uniformly from the mask with a separate stream for each agent."""

    def __init__(self, root_seed: int) -> None:
        self._root_seed = root_seed
        self._streams: dict[int, Random] = {}

    def reset(self, seed: int) -> None:
        self._root_seed = seed
        self._streams.clear()

    def __call__(
        self, snapshot: Snapshot, agent: AgentState, legal: ActionMask
    ) -> Action:
        return self._choose(agent.id, legal)

    def act(self, observation: Observation, legal_actions: ActionMask) -> Action:
        return self._choose(observation.agent.id, legal_actions)

    def _choose(self, agent_id: int, legal: ActionMask) -> Action:
        rng = self._streams.get(agent_id)
        if rng is None:
            namespace = f"policy/random/v{BASELINE_POLICY_VERSION}/agent/{agent_id}"
            rng = self._streams[agent_id] = make_rng(self._root_seed, namespace)
        return rng.choice(legal)


class HeuristicPolicy(_StatelessBaseline):
    def reset(self, seed: int) -> None:
        return None

    def act(self, observation: Observation, legal_actions: ActionMask) -> Action:
        return _heuristic(observation, legal_actions)


def heuristic_action(
    snapshot: Snapshot, agent: AgentState, legal: ActionMask
) -> Action:
    return _heuristic(
        observe(snapshot.tick, agent, snapshot.world, snapshot.market), legal
    )


def _heuristic(observation: Observation, legal: ActionMask) -> Action:
    return heuristic_choice(observation, legal)[0]


def heuristic_choice(observation: Observation, legal: ActionMask) -> tuple[Action, str]:
    """Select the first applicable v1 heuristic rule in its fixed order."""
    agent = observation.agent
    low_energy = agent.energy <= 50
    low_food = agent.food < 3
    low_money = agent.money < 5
    priorities = (
        (Action.EAT, low_energy),
        (Action.HARVEST, low_food),
        (Action.BUY, low_food),
        (Action.WORK, low_money),
        (Action.SELL, agent.food > 5),
    )
    for action, applicable in priorities:
        if applicable and action in legal:
            return action, action.value

    moves = [neighbor for neighbor in observation.neighbors if neighbor.action in legal]
    if low_food:
        for neighbor in moves:
            if neighbor.food > 0:
                return neighbor.action, "seek_food"
    if low_money:
        market = observation.market_position
        distance = manhattan_distance(agent.position, market)
        if distance > 1:
            for neighbor in moves:
                if manhattan_distance(neighbor.position, market) < distance:
                    return neighbor.action, "approach_market"
    if (
        low_energy
        and moves
        and not any(a in legal for a in (Action.EAT, Action.HARVEST, Action.BUY))
    ):
        return moves[0].action, "search"
    return (Action.REST if Action.REST in legal else Action.WAIT), "fallback"
