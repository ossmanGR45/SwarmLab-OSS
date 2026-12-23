"""Finite market and transactional resource transfers for world ruleset v1."""

from dataclasses import dataclass, replace

from .agents import Action, AgentState
from .ledger import Account, AccountKind, Commodity, LedgerEntry, LedgerReason
from .world import World, WorldView, manhattan_distance

MARKET_CAPACITY = 200
JOBS_PER_TICK = 5
MAX_JOBS_PER_TICK = 20
WAGE = 2
BUY_PRICE = 3
SELL_PRICE = 2
ENERGY_PER_FOOD = 10

_MARKET = Account(AccountKind.MARKET)
_TREASURY = Account(AccountKind.TREASURY)
_CONSUMPTION = Account(AccountKind.CONSUMPTION)
_SPOILAGE = Account(AccountKind.SPOILAGE)


@dataclass(frozen=True, slots=True)
class MarketState:
    food: int = 100
    treasury: int = 1_000
    jobs: int = JOBS_PER_TICK

    def __post_init__(self) -> None:
        if type(self.food) is not int or not 0 <= self.food <= MARKET_CAPACITY:
            raise ValueError("market food must be an integer between 0 and 200")
        if type(self.treasury) is not int or self.treasury < 0:
            raise ValueError("treasury must be a nonnegative integer")
        if type(self.jobs) is not int or not 0 <= self.jobs <= MAX_JOBS_PER_TICK:
            raise ValueError("remaining jobs must be an integer between 0 and 20")


@dataclass(frozen=True, slots=True)
class MarketTerms:
    buy_price: int = BUY_PRICE
    sell_price: int = SELL_PRICE
    wage: int = WAGE
    jobs: int = JOBS_PER_TICK

    def __post_init__(self) -> None:
        if (
            any(
                type(value) is not int
                for value in (self.buy_price, self.sell_price, self.wage, self.jobs)
            )
            or not 1 <= self.sell_price <= self.buy_price <= 4 * BUY_PRICE
            or self.sell_price > 4 * SELL_PRICE
            or not 1 <= self.wage <= 4 * WAGE
            or not 0 <= self.jobs <= MAX_JOBS_PER_TICK
        ):
            raise ValueError("market terms are outside the event ruleset bounds")


BASE_MARKET_TERMS = MarketTerms()


@dataclass(frozen=True, slots=True)
class MarketEconomy:
    energy_cap: int
    market: MarketState = MarketState()
    tick: int = 0
    entries: tuple[LedgerEntry, ...] = ()
    terms: MarketTerms = BASE_MARKET_TERMS

    def begin_tick(self, tick: int) -> MarketEconomy:
        return self.begin_modified_tick(tick, BASE_MARKET_TERMS)

    def begin_modified_tick(self, tick: int, terms: MarketTerms) -> MarketEconomy:
        return replace(
            self,
            tick=tick,
            market=replace(self.market, jobs=terms.jobs),
            entries=(),
            terms=terms,
        )

    def blocked_reason(
        self, agent: AgentState, action: Action, world: WorldView
    ) -> str | None:
        if not agent.alive:
            return "agent is dead"
        if action is Action.HARVEST:
            if agent.food >= agent.food_capacity:
                return "agent inventory full"
            return (
                None
                if world.patches.get(agent.position, 0) > 0
                else "patch out of food"
            )
        if action is Action.EAT:
            if agent.food == 0:
                return "agent out of food"
            return None if agent.energy < self.energy_cap else "energy is full"

        if manhattan_distance(agent.position, world.config.market_position) > 1:
            return "outside market range"
        if action is Action.WORK:
            if self.market.jobs == 0:
                return "no jobs remaining"
            return (
                None
                if self.market.treasury >= self.terms.wage
                else "insufficient treasury funds"
            )
        if action is Action.BUY:
            if self.market.food == 0:
                return "market out of food"
            if agent.food >= agent.food_capacity:
                return "agent inventory full"
            return (
                None
                if agent.money >= self.terms.buy_price
                else "insufficient agent funds"
            )
        if action is Action.SELL:
            if agent.food == 0:
                return "agent out of food"
            if self.market.food == MARKET_CAPACITY:
                return "market inventory full"
            return (
                None
                if self.market.treasury >= self.terms.sell_price
                else "insufficient treasury funds"
            )
        raise ValueError(f"unsupported economy action {action!r}")

    def apply(
        self, agent: AgentState, action: Action, world: World
    ) -> tuple[MarketEconomy, AgentState]:
        reason = self.blocked_reason(
            agent, action, WorldView(world.config, world.patches)
        )
        if reason is not None:
            raise ValueError(reason)
        account = Account(AccountKind.AGENT, agent.id)
        market = self.market
        entries: tuple[LedgerEntry, ...]
        match action:
            case Action.HARVEST:
                patch = Account(AccountKind.PATCH, agent.position)
                world.harvest_food(agent.position)
                agent = replace(agent, food=agent.food + 1)
                entries = (self._entry(action, Commodity.FOOD, 1, patch, account),)
            case Action.EAT:
                agent = replace(
                    agent,
                    food=agent.food - 1,
                    energy=min(self.energy_cap, agent.energy + ENERGY_PER_FOOD),
                )
                entries = (
                    self._entry(action, Commodity.FOOD, 1, account, _CONSUMPTION),
                )
            case Action.WORK:
                wage = self.terms.wage
                market = replace(
                    market, jobs=market.jobs - 1, treasury=market.treasury - wage
                )
                agent = replace(agent, money=agent.money + wage)
                entries = (
                    self._entry(action, Commodity.CREDITS, wage, _TREASURY, account),
                )
            case Action.BUY:
                price = self.terms.buy_price
                market = replace(
                    market, food=market.food - 1, treasury=market.treasury + price
                )
                agent = replace(agent, food=agent.food + 1, money=agent.money - price)
                entries = (
                    self._entry(action, Commodity.FOOD, 1, _MARKET, account),
                    self._entry(action, Commodity.CREDITS, price, account, _TREASURY),
                )
            case Action.SELL:
                price = self.terms.sell_price
                market = replace(
                    market, food=market.food + 1, treasury=market.treasury - price
                )
                agent = replace(agent, food=agent.food - 1, money=agent.money + price)
                entries = (
                    self._entry(action, Commodity.FOOD, 1, account, _MARKET),
                    self._entry(action, Commodity.CREDITS, price, _TREASURY, account),
                )
            case _:
                raise ValueError(f"unsupported economy action {action!r}")
        return replace(self, market=market, entries=self.entries + entries), agent

    def on_death(self, agent: AgentState) -> tuple[MarketEconomy, AgentState]:
        if agent.alive:
            raise ValueError("death settlement requires a deceased agent")
        if agent.food == 0 and agent.money == 0:
            return self, agent
        account = Account(AccountKind.AGENT, agent.id)
        entries = list(self.entries)
        if agent.food:
            entries.append(
                self._entry(
                    LedgerReason.DEATH, Commodity.FOOD, agent.food, account, _SPOILAGE
                )
            )
        if agent.money:
            entries.append(
                self._entry(
                    LedgerReason.DEATH,
                    Commodity.CREDITS,
                    agent.money,
                    account,
                    _TREASURY,
                )
            )
        market = replace(self.market, treasury=self.market.treasury + agent.money)
        return replace(self, market=market, entries=tuple(entries)), replace(
            agent, food=0, money=0
        )

    def _entry(
        self,
        reason: Action | LedgerReason,
        commodity: Commodity,
        amount: int,
        source: Account,
        destination: Account,
    ) -> LedgerEntry:
        return LedgerEntry(self.tick, reason, commodity, amount, source, destination)
