"""Synchronous agent decisions and deterministic tick resolution."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum
from types import MappingProxyType
from typing import Protocol

from .agents import Action, AgentConfig, AgentState, move_destination, spawn_agents
from .economy import BASE_MARKET_TERMS, MarketEconomy, MarketState
from .events import (
    EventEffects,
    EventKind,
    ScheduledEvent,
    compose_effects,
    validate_schedule,
)
from .ledger import LedgerEntry, initialization_entries, regeneration_entries
from .policy import ActionMask
from .randomness import make_rng
from .world import SEASONAL_WORLD_RULESET_VERSION, World, WorldConfig, WorldView


class Economy(Protocol):
    """Tick-local transitions that leave the previous economy state intact."""

    def blocked_reason(
        self, agent: AgentState, action: Action, world: WorldView
    ) -> str | None:
        """Return why an economy action is unavailable, or None if it is legal."""
        ...

    def apply(
        self, agent: AgentState, action: Action, world: World
    ) -> tuple[Economy, AgentState]:
        """Apply a revalidated action to staged world and agent resources."""
        ...

    def on_death(self, agent: AgentState) -> tuple[Economy, AgentState]:
        """Settle a newly deceased agent's inventory and money."""
        ...


@dataclass(frozen=True, slots=True)
class Snapshot:
    tick: int
    world: WorldView
    agents: tuple[AgentState, ...]
    market: MarketState | None = None


type Blocked = dict[int, dict[Action, str]]
type ChooseAction = Callable[[Snapshot, AgentState, ActionMask], Action]
type PrepareDecisions = Callable[
    [Snapshot, tuple[tuple[AgentState, ActionMask], ...]], None
]


class PolicyActionError(ValueError):
    """A selector returned an action outside the pre-action legal mask."""


@dataclass(frozen=True, slots=True)
class ActionOutcome:
    agent_id: int
    intended: Action
    executed: Action
    conflict_reason: str | None = None


class StopReason(StrEnum):
    EXTINCTION = "extinction"
    TIME_LIMIT = "time_limit"


@dataclass(frozen=True, slots=True)
class TickResult:
    tick: int
    food_regenerated: int
    outcomes: tuple[ActionOutcome, ...]
    deaths: tuple[int, ...]
    snapshot: Snapshot
    stop_reason: StopReason | None
    ledger: tuple[LedgerEntry, ...] = ()
    active_event_ids: tuple[str, ...] = ()


class Simulation:
    def __init__(
        self,
        world: WorldConfig = WorldConfig(),
        agents: AgentConfig = AgentConfig(),
        economy: Economy | None = None,
        *,
        events: tuple[ScheduledEvent, ...] = (),
    ) -> None:
        self._events = validate_schedule(events, world, agents.duration)
        if not isinstance(economy, MarketEconomy) and any(
            event.kind is EventKind.ECONOMIC_CRISIS for event in self._events
        ):
            raise ValueError("an economic crisis requires the market economy")
        self._active_events: tuple[ScheduledEvent, ...] = ()
        self._event_effects = EventEffects()
        self._world = World(world)
        self._agents = spawn_agents(world, agents)
        self._initial_ledger: tuple[LedgerEntry, ...] = ()
        if isinstance(economy, MarketEconomy):
            if economy.energy_cap != agents.energy_cap:
                raise ValueError(
                    "market economy must use the configured agent energy cap"
                )
            self._initial_ledger = initialization_entries(
                self._world, self._agents, economy.market.food, economy.market.treasury
            )
        self._config = agents
        self._economy = economy
        self._tick = 0
        self._stop_reason: StopReason | None = None
        self._stepping = False

    @classmethod
    def with_market(
        cls,
        world: WorldConfig = WorldConfig(),
        agents: AgentConfig = AgentConfig(),
        *,
        events: tuple[ScheduledEvent, ...] = (),
    ) -> Simulation:
        """Create a headless simulation with the v1 market and ledger."""
        return cls(
            world, agents, MarketEconomy(energy_cap=agents.energy_cap), events=events
        )

    @property
    def initial_ledger(self) -> tuple[LedgerEntry, ...]:
        return self._initial_ledger

    @property
    def stop_reason(self) -> StopReason | None:
        return self._stop_reason

    def snapshot(self) -> Snapshot:
        return _snapshot(self._tick, self._world, self._agents, self._economy)

    def step(
        self,
        choose: ChooseAction,
        *,
        prepare: PrepareDecisions | None = None,
        blocked: Blocked | None = None,
        on_resolved: Callable[[TickResult], None] | None = None,
    ) -> TickResult:
        """Run one tick. A failed decision leaves the simulation at its prior tick."""
        if self._stepping:
            raise RuntimeError("simulation is already stepping")
        if self._stop_reason is not None:
            raise RuntimeError(f"simulation has stopped: {self._stop_reason}")
        self._stepping = True
        try:
            return self._step(choose, prepare, on_resolved, blocked)
        finally:
            self._stepping = False

    def _step(
        self,
        choose: ChooseAction,
        prepare: PrepareDecisions | None,
        on_resolved: Callable[[TickResult], None] | None,
        blocked: Blocked | None,
    ) -> TickResult:
        tick = self._tick
        active = tuple(event for event in self._events if event.active_at(tick))
        fractional = self._world.config.ruleset >= SEASONAL_WORLD_RULESET_VERSION
        effects = (
            self._event_effects
            if active == self._active_events
            else compose_effects(active, self._world.patches, fractional=fractional)
        )
        world = self._world.copy()
        food_regenerated = (
            world.regenerate_food_v2(tick, effects.patch_factors)
            if fractional
            else world.regenerate_food(effects.patch_rates)
        )
        economy = self._economy
        ledger: tuple[LedgerEntry, ...] = ()
        if isinstance(economy, MarketEconomy):
            economy = (
                economy.begin_tick(tick)
                if effects.market == BASE_MARKET_TERMS
                else economy.begin_modified_tick(tick, effects.market)
            )
            ledger = regeneration_entries(tick, self._world, world)
        pre_action = _snapshot(tick, world, self._agents, economy)
        intentions = self._collect_intentions(
            choose, pre_action, economy, prepare, blocked
        )
        order = list(intentions)
        make_rng(world.config.root_seed, f"scheduler.order/{tick}").shuffle(order)

        agents = list(self._agents)
        outcomes = []
        world_view = WorldView(world.config, world.patches)
        for agent_id in order:
            agent, action = agents[agent_id], intentions[agent_id]
            agent, economy, outcome = self._resolve(
                agent, action, world, world_view, economy
            )
            agents[agent_id] = replace(agent, action_count=agent.action_count + 1)
            outcomes.append(outcome)

        deaths = []
        for agent_id in intentions:
            agent = agents[agent_id]
            agent = replace(agent, energy=max(0, agent.energy - 2), age=agent.age + 1)
            if not agent.alive:
                deaths.append(agent_id)
                if economy is not None:
                    economy, settled = economy.on_death(agent)
                    agent = replace(agent, food=settled.food, money=settled.money)
            agents[agent_id] = agent

        next_tick = tick + 1
        next_agents = tuple(agents)
        stop_reason = None
        if len(deaths) == len(intentions):
            stop_reason = StopReason.EXTINCTION
        elif next_tick == self._config.duration:
            stop_reason = StopReason.TIME_LIMIT
        if isinstance(economy, MarketEconomy):
            ledger += economy.entries
        result = TickResult(
            tick,
            food_regenerated,
            tuple(outcomes),
            tuple(deaths),
            _snapshot(next_tick, world, next_agents, economy),
            stop_reason,
            ledger,
            tuple(event.event_id for event in active),
        )
        if on_resolved is not None:
            on_resolved(result)
        self._world = world
        self._agents = next_agents
        self._economy = economy
        self._active_events = active
        self._event_effects = effects
        self._tick = next_tick
        self._stop_reason = stop_reason
        return result

    def _collect_intentions(
        self,
        choose: ChooseAction,
        snapshot: Snapshot,
        economy: Economy | None,
        prepare: PrepareDecisions | None,
        blocked: Blocked | None,
    ) -> dict[int, Action]:
        decisions = []
        for agent in snapshot.agents:
            if not agent.alive:
                continue
            reasons = blocked.get(agent.id) if blocked is not None else None
            if reasons is not None:
                reasons.clear()
            allowed: list[Action] = []
            for action in Action:
                reason = self._blocked_reason(agent, action, snapshot.world, economy)
                if reason is None:
                    allowed.append(action)
                elif reasons is not None:
                    reasons[action] = reason
            decisions.append((agent, tuple(allowed)))
        if prepare is not None:
            prepare(snapshot, tuple(decisions))

        intents = {}
        for agent, legal in decisions:
            action = choose(snapshot, agent, legal)
            if not isinstance(action, Action) or action not in legal:
                raise PolicyActionError(
                    f"agent {agent.id} selected illegal action {action!r}"
                )
            intents[agent.id] = action
        return intents

    def _blocked_reason(
        self,
        agent: AgentState,
        action: Action,
        world: WorldView,
        economy: Economy | None,
    ) -> str | None:
        destination = move_destination(agent.position, action)
        if destination is not None:
            if not world.config.contains(destination):
                return "grid boundary"
            if agent.energy < world.config.movement_energy_cost:
                return "insufficient movement energy"
            return None
        if action is Action.REST:
            return None if agent.energy < self._config.energy_cap else "energy is full"
        if action is Action.WAIT:
            return None
        return (
            "economy unavailable"
            if economy is None
            else economy.blocked_reason(agent, action, world)
        )

    def _resolve(
        self,
        agent: AgentState,
        action: Action,
        world: World,
        view: WorldView,
        economy: Economy | None,
    ) -> tuple[AgentState, Economy | None, ActionOutcome]:
        agent_id = agent.id
        reason = self._blocked_reason(agent, action, view, economy)
        if reason is not None:
            return agent, economy, ActionOutcome(agent_id, action, Action.WAIT, reason)
        destination = move_destination(agent.position, action)
        if destination is not None:
            agent = replace(
                agent,
                position=destination,
                energy=agent.energy - world.config.movement_energy_cost,
            )
        elif action is Action.REST:
            agent = replace(agent, energy=agent.energy + 1)
        elif action is not Action.WAIT and economy is not None:
            economy, updated = economy.apply(agent, action, world)
            agent = replace(
                agent, food=updated.food, money=updated.money, energy=updated.energy
            )
        return agent, economy, ActionOutcome(agent_id, action, action)


def _snapshot(
    tick: int, world: World, agents: tuple[AgentState, ...], economy: Economy | None
) -> Snapshot:
    market = economy.market if isinstance(economy, MarketEconomy) else None
    return Snapshot(
        tick,
        WorldView(world.config, MappingProxyType(dict(world.patches))),
        agents,
        market,
    )
