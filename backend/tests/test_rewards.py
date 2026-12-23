from types import MappingProxyType

import pytest

from swarmlab.simulation.agents import Action, AgentState
from swarmlab.simulation.ledger import (
    Account,
    AccountKind,
    Commodity,
    LedgerEntry,
    LedgerReason,
)
from swarmlab.simulation.policy import Observation
from swarmlab.simulation.rewards import QLearningReward
from swarmlab.simulation.scheduler import (
    ActionOutcome,
    Snapshot,
    StopReason,
    TickResult,
)
from swarmlab.simulation.world import WorldConfig, WorldView

AGENT = Account(AccountKind.AGENT, 0)
TREASURY = Account(AccountKind.TREASURY)


def reward_values(
    before: AgentState,
    after: AgentState,
    outcome: ActionOutcome,
    ledger: tuple[LedgerEntry, ...],
    *,
    cap: int = 100,
    stop: StopReason | None = None,
) -> dict[str, float]:
    world = WorldView(WorldConfig(), MappingProxyType({}))
    observation = Observation(0, before, 0, (), (10, 10), None)
    snapshot = Snapshot(1, world, (after,))
    deaths = () if after.alive else (after.id,)
    result = TickResult(0, 0, (outcome,), deaths, snapshot, stop, ledger)
    return {c.name: c.value for c in QLearningReward(cap)(observation, outcome, result)}


@pytest.mark.parametrize(("energy", "expected_food"), [(90, 0.05), (91, 0.0)])
def test_eat_reward_uses_starting_energy_cutoff_and_consumption(
    energy: int, expected_food: float
) -> None:
    before = AgentState(0, (10, 10), energy, 50, food=1)
    after = AgentState(0, (10, 10), 98, 50)
    eat = ActionOutcome(0, Action.EAT, Action.EAT)
    ledger = (
        LedgerEntry(
            0, Action.EAT, Commodity.FOOD, 1, AGENT, Account(AccountKind.CONSUMPTION)
        ),
    )
    assert reward_values(
        before, after, eat, ledger, stop=StopReason.TIME_LIMIT
    ) == pytest.approx(
        {
            "survival": 1,
            "energy": (98 - energy) / 1000,
            "food_use": expected_food,
            "economy": 0,
            "death": 0,
        }
    )


@pytest.mark.parametrize(
    ("action", "amount", "source", "destination", "expected"),
    [
        (Action.WORK, 2, TREASURY, AGENT, 0.04),
        (Action.BUY, 3, AGENT, TREASURY, -0.06),
        (Action.SELL, 2, TREASURY, AGENT, 0.04),
        (Action.WORK, 9, TREASURY, AGENT, 0.1),
        (Action.BUY, 9, AGENT, TREASURY, -0.1),
    ],
)
def test_trade_and_work_rewards_follow_signed_ledger_delta_with_clamp(
    action: Action, amount: int, source: Account, destination: Account, expected: float
) -> None:
    before = AgentState(0, (10, 10), 100, 50)
    after = AgentState(0, (10, 10), 98, 50)
    ledger = (LedgerEntry(0, action, Commodity.CREDITS, amount, source, destination),)
    rewards = reward_values(
        before, after, ActionOutcome(0, action, action), ledger, cap=125
    )
    assert rewards["economy"] == pytest.approx(expected)
    assert rewards["energy"] == pytest.approx(0.1 * -2 / 125)


def test_death_excludes_inheritance_and_other_agents_from_economic_credit() -> None:
    before = AgentState(0, (10, 10), 2, 50, food=1)
    after = AgentState(0, (10, 10), 0, 0)
    ledger = (
        LedgerEntry(0, Action.WORK, Commodity.CREDITS, 2, TREASURY, AGENT),
        LedgerEntry(
            0,
            Action.WORK,
            Commodity.CREDITS,
            9,
            TREASURY,
            Account(AccountKind.AGENT, 1),
        ),
        LedgerEntry(0, LedgerReason.DEATH, Commodity.CREDITS, 52, AGENT, TREASURY),
        LedgerEntry(
            0,
            LedgerReason.DEATH,
            Commodity.FOOD,
            1,
            AGENT,
            Account(AccountKind.SPOILAGE),
        ),
    )
    assert reward_values(
        before, after, ActionOutcome(0, Action.WORK, Action.WORK), ledger
    ) == pytest.approx(
        {
            "survival": 0,
            "energy": -0.002,
            "food_use": 0,
            "economy": 0.04,
            "death": -10,
        }
    )


def test_contested_work_executes_wait_and_earns_no_economy_reward() -> None:
    before = AgentState(0, (10, 10), 10, 50)
    after = AgentState(0, (10, 10), 8, 50)
    ledger = (
        LedgerEntry(
            0,
            Action.WORK,
            Commodity.CREDITS,
            2,
            TREASURY,
            Account(AccountKind.AGENT, 1),
        ),
    )
    outcome = ActionOutcome(0, Action.WORK, Action.WAIT, "job taken")
    assert reward_values(before, after, outcome, ledger) == pytest.approx(
        {
            "survival": 1,
            "energy": -0.002,
            "food_use": 0,
            "economy": 0,
            "death": 0,
        }
    )
