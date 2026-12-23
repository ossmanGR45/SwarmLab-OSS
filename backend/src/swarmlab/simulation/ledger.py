"""Balanced food and credit entries for world ruleset v1."""

from dataclasses import dataclass
from enum import StrEnum

from .agents import Action, AgentState
from .world import Coordinate, World

LEDGER_SCHEMA_VERSION = 1


class Commodity(StrEnum):
    FOOD = "food"
    CREDITS = "credits"


class AccountKind(StrEnum):
    AGENT = "agent"
    PATCH = "patch"
    MARKET = "market"
    TREASURY = "treasury"
    INITIALIZATION = "initialization"
    REGENERATION = "regeneration"
    CONSUMPTION = "consumption"
    SPOILAGE = "spoilage"


@dataclass(frozen=True, slots=True)
class Account:
    kind: AccountKind
    key: int | Coordinate | None = None


class LedgerReason(StrEnum):
    INITIALIZATION = "initialization"
    REGENERATION = "regeneration"
    DEATH = "death"


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    tick: int | None
    reason: Action | LedgerReason
    commodity: Commodity
    amount: int
    source: Account
    destination: Account


def initialization_entries(
    world: World, agents: tuple[AgentState, ...], market_food: int, treasury: int
) -> tuple[LedgerEntry, ...]:
    balances = [
        (Account(AccountKind.PATCH, position), Commodity.FOOD, stock)
        for position, stock in world.patches.items()
    ]
    balances.append((Account(AccountKind.MARKET), Commodity.FOOD, market_food))
    balances.append((Account(AccountKind.TREASURY), Commodity.CREDITS, treasury))
    for agent in agents:
        account = Account(AccountKind.AGENT, agent.id)
        balances.append((account, Commodity.FOOD, agent.food))
        balances.append((account, Commodity.CREDITS, agent.money))
    source = Account(AccountKind.INITIALIZATION)
    return tuple(
        LedgerEntry(
            None, LedgerReason.INITIALIZATION, commodity, amount, source, account
        )
        for account, commodity, amount in balances
        if amount > 0
    )


def regeneration_entries(
    tick: int, before: World, after: World
) -> tuple[LedgerEntry, ...]:
    source = Account(AccountKind.REGENERATION)
    old_stocks = before.patches
    changes = []
    for position, stock in after.patches.items():
        added = stock - old_stocks[position]
        if added > 0:
            changes.append(
                LedgerEntry(
                    tick,
                    LedgerReason.REGENERATION,
                    Commodity.FOOD,
                    added,
                    source,
                    Account(AccountKind.PATCH, position),
                )
            )
    return tuple(changes)
