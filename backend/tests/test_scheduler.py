from dataclasses import FrozenInstanceError, dataclass, replace

import pytest

from swarmlab.simulation.agents import Action, AgentConfig, AgentState
from swarmlab.simulation.scheduler import (
    Economy,
    PolicyActionError,
    Simulation,
    Snapshot,
    StopReason,
    WorldView,
)
from swarmlab.simulation.world import World, WorldConfig


def wait(_: Snapshot, agent: AgentState, legal: tuple[Action, ...]) -> Action:
    assert agent.alive
    assert Action.WAIT in legal
    return Action.WAIT


def test_action_ids_and_order_are_stable() -> None:
    assert tuple(action.value for action in Action) == (
        "move_north",
        "move_east",
        "move_south",
        "move_west",
        "harvest",
        "eat",
        "work",
        "buy",
        "sell",
        "rest",
        "wait",
    )


def test_spawn_and_scheduler_v1_fixtures() -> None:
    world = WorldConfig(width=10, height=11)
    population = AgentConfig(population=10)
    sim = Simulation(world, population)
    initial = sim.snapshot().agents

    assert tuple(agent.id for agent in initial) == tuple(range(10))
    assert tuple(agent.position for agent in initial) == (
        (8, 10),
        (4, 1),
        (7, 1),
        (7, 8),
        (6, 6),
        (6, 0),
        (1, 1),
        (1, 4),
        (0, 4),
        (2, 4),
    )
    assert all(a.energy == 100 and a.money == 50 and a.food == 0 for a in initial)
    assert all(a.alive and a.age == 0 and a.action_count == 0 for a in initial)
    assert (
        Simulation(replace(world, root_seed=43), population).snapshot().agents
        != initial
    )

    first, second = sim.step(wait), sim.step(wait)
    assert tuple(o.agent_id for o in first.outcomes) == (8, 7, 4, 6, 9, 3, 0, 5, 1, 2)
    assert tuple(o.agent_id for o in second.outcomes) == (9, 5, 6, 1, 2, 3, 0, 7, 8, 4)
    replicate = Simulation(world, population)
    assert (replicate.step(wait), replicate.step(wait)) == (first, second)


def test_spawn_allows_shared_cells_and_covers_market() -> None:
    world = WorldConfig(10, 10)
    sim = Simulation(world, AgentConfig(population=500))
    positions = {agent.position for agent in sim.snapshot().agents}

    assert world.market_position in positions
    assert all(world.contains(position) for position in positions)
    assert len(positions) < len(sim.snapshot().agents) == 500


def test_all_decisions_see_one_immutable_post_regeneration_snapshot() -> None:
    sim = Simulation(agents=AgentConfig(population=10))
    initial = sim.snapshot()
    seen = []

    def choose(
        snapshot: Snapshot, agent: AgentState, legal: tuple[Action, ...]
    ) -> Action:
        seen.append((snapshot, agent.id))
        assert snapshot.tick == 0
        assert snapshot.agents == initial.agents
        assert set(snapshot.world.patches.values()) == {6}
        assert Action.REST not in legal
        return wait(snapshot, agent, legal)

    tick = sim.step(choose)
    pre_action = seen[0][0]
    assert [agent_id for _, agent_id in seen] == list(range(10))
    assert all(snapshot is pre_action for snapshot, _ in seen)
    assert tick.tick == 0 and tick.snapshot.tick == 1
    assert set(initial.world.patches.values()) == {5}
    assert tick.food_regenerated == len(initial.world.patches)
    with pytest.raises(TypeError):
        pre_action.world.patches[next(iter(pre_action.world.patches))] = 0
    with pytest.raises(FrozenInstanceError):
        pre_action.agents[0].energy = 0
    sim.step(wait)
    assert set(pre_action.world.patches.values()) == {6}


def test_movement_mask_and_post_action_metabolism() -> None:
    world = WorldConfig(10, 11)
    sim = Simulation(world, AgentConfig(population=10, initial_energy=3))
    initial = sim.snapshot().agents

    def choose(_: Snapshot, agent: AgentState, legal: tuple[Action, ...]) -> Action:
        if agent.id == 5:
            assert agent.position == (6, 0)
            assert Action.MOVE_NORTH not in legal
            return Action.MOVE_EAST
        if agent.id == 8:
            assert Action.MOVE_WEST not in legal
            return Action.REST
        return Action.WAIT

    tick = sim.step(choose)
    agents = tick.snapshot.agents
    assert all(world.contains(agent.position) for agent in agents)
    assert agents[5].position == (7, 0)
    assert agents[5].energy == 0 and not agents[5].alive
    assert tick.deaths == (5,)
    assert agents[8].energy == 2
    assert agents[0].energy == 1 and agents[0].position == initial[0].position
    assert all(agent.age == 1 and agent.action_count == 1 for agent in agents)

    next_tick = sim.step(wait)
    assert 5 not in {outcome.agent_id for outcome in next_tick.outcomes}
    assert next_tick.snapshot.agents[5] == agents[5]


@pytest.mark.parametrize("action", [Action.REST, Action.HARVEST, "wait"])
def test_illegal_intention_rolls_back_without_consuming_tick(action: Action) -> None:
    sim = Simulation()
    initial = sim.snapshot()

    def choose(_: Snapshot, agent: AgentState, legal: tuple[Action, ...]) -> Action:
        return action if agent.id == 1 else legal[-1]

    with pytest.raises(PolicyActionError, match="agent 1 selected illegal action"):
        sim.step(choose)

    assert sim.snapshot() == initial
    assert sim.step(wait) == Simulation().step(wait)


@dataclass(frozen=True)
class OneJob(Economy):
    jobs: int = 1

    def blocked_reason(
        self, agent: AgentState, action: Action, world: WorldView
    ) -> str | None:
        if action is not Action.WORK:
            return "fixture only provides a job"
        return None if self.jobs else "job taken"

    def apply(
        self, agent: AgentState, action: Action, world: World
    ) -> tuple[Economy, AgentState]:
        assert action is Action.WORK and self.jobs == 1
        return replace(self, jobs=0), replace(agent, money=agent.money + 2)

    def on_death(self, agent: AgentState) -> tuple[Economy, AgentState]:
        assert not agent.alive
        return self, replace(agent, money=agent.money - 1)


def test_shared_economy_intentions_revalidate_and_record_conflict() -> None:
    sim = Simulation(agents=AgentConfig(population=10), economy=OneJob())

    def choose(_: Snapshot, agent: AgentState, legal: tuple[Action, ...]) -> Action:
        assert Action.WORK in legal
        return Action.WORK

    tick = sim.step(choose)
    winner, *others = tick.outcomes
    assert winner.intended is winner.executed is Action.WORK
    assert winner.conflict_reason is None
    assert all(action.intended is Action.WORK for action in others)
    assert all(
        action.executed is Action.WAIT and action.conflict_reason == "job taken"
        for action in others
    )
    assert tick.snapshot.agents[winner.agent_id].money == 52
    assert sum(agent.money for agent in tick.snapshot.agents) == 502

    def after_job(
        snapshot: Snapshot, agent: AgentState, legal: tuple[Action, ...]
    ) -> Action:
        assert Action.WORK not in legal
        return wait(snapshot, agent, legal)

    sim.step(after_job)


def test_economy_failure_rolls_back_staged_world_and_agent_effects() -> None:
    class FailingJob(OneJob):
        def apply(
            self, agent: AgentState, action: Action, world: World
        ) -> tuple[Economy, AgentState]:
            if self.jobs == 1:
                world.regenerate_food()
                raise RuntimeError("fixture cannot apply second job")
            return replace(self, jobs=1), replace(agent, money=agent.money + 2)

    config = AgentConfig(population=10)
    sim = Simulation(agents=config, economy=FailingJob(jobs=2))
    initial = sim.snapshot()
    for _ in range(2):
        with pytest.raises(RuntimeError, match="cannot apply second job"):
            sim.step(lambda snapshot, agent, legal: Action.WORK)
        assert sim.snapshot() == initial

    assert sim.step(wait) == Simulation(agents=config).step(wait)


def test_death_hook_runs_once_and_extinction_is_terminal() -> None:
    sim = Simulation(
        agents=AgentConfig(population=10, initial_energy=2), economy=OneJob()
    )

    def rest_except_first(
        _: Snapshot, agent: AgentState, legal: tuple[Action, ...]
    ) -> Action:
        return Action.WAIT if agent.id == 0 else Action.REST

    first = sim.step(rest_except_first)
    assert first.deaths == (0,)
    assert first.snapshot.agents[0].money == 49
    last = sim.step(wait)
    assert last.deaths == tuple(range(1, 10))
    assert last.snapshot.agents[0] == first.snapshot.agents[0]
    assert all(a.money == 49 and a.energy == 0 for a in last.snapshot.agents)
    assert last.stop_reason is sim.stop_reason is StopReason.EXTINCTION
    with pytest.raises(RuntimeError, match="stopped: extinction"):
        sim.step(wait)


def test_time_limit_leaves_survivors_alive() -> None:
    sim = Simulation(
        agents=AgentConfig(
            population=10, duration=100, energy_cap=201, initial_energy=201
        )
    )
    for _ in range(100):
        tick = sim.step(wait)

    assert tick.stop_reason is sim.stop_reason is StopReason.TIME_LIMIT
    assert tick.tick == 99 and tick.snapshot.tick == 100
    assert tick.deaths == ()
    assert all(
        agent.alive and agent.energy == 1 and agent.age == 100
        for agent in tick.snapshot.agents
    )
    with pytest.raises(RuntimeError, match="stopped: time_limit"):
        sim.step(wait)


def test_reentrant_step_is_rejected_without_advancing() -> None:
    sim = Simulation()
    initial = sim.snapshot()

    def choose(*_: object) -> Action:
        sim.step(wait)
        return Action.WAIT

    with pytest.raises(RuntimeError, match="already stepping"):
        sim.step(choose)
    assert sim.snapshot() == initial
    assert sim.step(wait).tick == 0


@pytest.mark.parametrize(
    "config",
    [
        {"population": 9},
        {"population": 501},
        {"duration": 99},
        {"duration": 10_001},
        {"energy_cap": 0},
        {"initial_energy": 0},
        {"initial_energy": 101},
        {"initial_money": -1},
        {"population": True},
        {"initial_money": 1.5},
    ],
)
def test_invalid_agent_config(config: dict[str, int]) -> None:
    with pytest.raises(ValueError, match=next(iter(config))):
        AgentConfig(**config)
