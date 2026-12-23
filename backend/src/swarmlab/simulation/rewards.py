"""Versioned reward components for the tabular learner."""

from dataclasses import dataclass

from .agents import Action
from .ledger import Account, AccountKind, Commodity
from .policy import Observation, RewardComponent
from .scheduler import ActionOutcome, TickResult

REWARD_VERSION = 1


@dataclass(frozen=True, slots=True)
class QLearningReward:
    energy_cap: int

    def __post_init__(self) -> None:
        if type(self.energy_cap) is not int or self.energy_cap < 1:
            raise ValueError("energy_cap must be a positive integer")

    def __call__(
        self, observation: Observation, outcome: ActionOutcome, result: TickResult
    ) -> tuple[RewardComponent, ...]:
        before = observation.agent
        after = result.snapshot.agents[outcome.agent_id]
        account = Account(AccountKind.AGENT, before.id)
        food_consumed = 0
        credit_delta = 0
        if outcome.executed is Action.EAT and before.energy * 10 <= self.energy_cap * 9:
            food_consumed = sum(
                entry.amount
                for entry in result.ledger
                if entry.reason is Action.EAT
                and entry.commodity is Commodity.FOOD
                and entry.source == account
                and entry.destination.kind is AccountKind.CONSUMPTION
            )
        if outcome.executed in (Action.WORK, Action.BUY, Action.SELL):
            for entry in result.ledger:
                if (
                    entry.reason is outcome.executed
                    and entry.commodity is Commodity.CREDITS
                ):
                    if entry.destination == account:
                        credit_delta += entry.amount
                    elif entry.source == account:
                        credit_delta -= entry.amount
        return (
            RewardComponent("survival", 1.0 if after.alive else 0.0),
            RewardComponent(
                "energy", 0.1 * ((after.energy - before.energy) / self.energy_cap)
            ),
            RewardComponent("food_use", 0.05 * food_consumed),
            RewardComponent("economy", 0.02 * max(-5, min(credit_delta, 5))),
            RewardComponent("death", 0.0 if after.alive else -10.0),
        )
