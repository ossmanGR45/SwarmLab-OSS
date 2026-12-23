from collections.abc import Callable
from dataclasses import FrozenInstanceError

import pytest

from swarmlab.simulation.agents import Action, AgentConfig
from swarmlab.simulation.baselines import HeuristicPolicy, RandomPolicy
from swarmlab.simulation.economy import MarketEconomy, MarketState
from swarmlab.simulation.episode import PolicyEpisode
from swarmlab.simulation.policy import (
    ActionMask,
    Observation,
    Policy,
    PolicyState,
    RewardComponent,
    TerminalReason,
    Transition,
    observe,
)
from swarmlab.simulation.scheduler import (
    ActionOutcome,
    PolicyActionError,
    Simulation,
    StopReason,
    TickResult,
)
from swarmlab.simulation.world import WorldConfig


class RecordingPolicy:
    def __init__(self) -> None:
        self.seeds: list[int] = []
        self.decisions: dict[tuple[int, int], tuple[Observation, ActionMask]] = {}
        self.events: list[str] = []
        self.transitions: list[Transition] = []
        self.learned = 0

    def reset(self, seed: int) -> None:
        self.seeds.append(seed)
        self.decisions.clear()
        self.events.clear()
        self.transitions.clear()

    def act(self, observation: Observation, legal_actions: ActionMask) -> Action:
        self.decisions[observation.tick, observation.agent.id] = (
            observation,
            legal_actions,
        )
        self.events.append("act")
        return Action.WAIT

    def learn(self, transition: Transition) -> None:
        self.transitions.append(transition)
        self.events.append("learn")
        self.learned += 1

    def export_state(self) -> PolicyState:
        return {"learned": self.learned}

    def import_state(self, state: PolicyState) -> None:
        learned = state.get("learned")
        if type(learned) is not int or learned < 0:
            raise ValueError("expected nonnegative learned count")
        self.learned = learned


@pytest.mark.parametrize(
    "create_policy",
    [RecordingPolicy, lambda: RandomPolicy(42), HeuristicPolicy],
    ids=["fixture", "random", "heuristic"],
)
def test_policies_use_the_same_episode_and_legal_mask(
    create_policy: Callable[[], Policy],
) -> None:
    world = WorldConfig(10, 11, 42)
    sim = Simulation.with_market(world, AgentConfig(population=10))
    episode = PolicyEpisode(sim, create_policy(), seed=world.root_seed)
    assert len(episode.step().outcomes) == 10
    assert sim.snapshot().tick == 1


def test_nonterminal_transitions_are_completed_before_the_next_decisions() -> None:
    simulation = Simulation.with_market(WorldConfig(10, 11), AgentConfig(population=10))
    policy = RecordingPolicy()
    episode = PolicyEpisode(simulation, policy, seed=41, learning=True)
    first = episode.step()
    assert policy.transitions == []
    first_observation, first_mask = policy.decisions[0, 0]
    assert first_observation.tick == 0 and first_mask[-1] is Action.WAIT
    assert first_observation.agent.energy == 100 and Action.REST not in first_mask
    with pytest.raises(FrozenInstanceError):
        first_observation.agent.energy = 0
    with pytest.raises(FrozenInstanceError):
        first_observation.neighbors[0].food = 0

    second = episode.step()
    assert policy.events == ["act"] * 10 + ["learn"] * 10 + ["act"] * 10
    assert policy.seeds == [41]
    assert len(policy.transitions) == 10
    for transition in policy.transitions:
        agent_id = transition.observation.agent.id
        next_observation, next_mask = policy.decisions[1, agent_id]
        assert transition.observation is policy.decisions[0, agent_id][0]
        assert transition.next_observation is next_observation
        assert transition.next_legal_actions is next_mask
        assert transition.terminal_reason is None and transition.reward_components == ()
        assert next_observation.agent == first.snapshot.agents[agent_id]
        assert next_observation.food_here == second.snapshot.world.patches.get(
            next_observation.agent.position, 0
        )
        assert all(
            neighbor.food == second.snapshot.world.patches.get(neighbor.position, 0)
            for neighbor in next_observation.neighbors
        )
        assert Action.REST in next_mask
    assert any(
        neighbor.food == 7
        for observation, _ in policy.decisions.values()
        if observation.tick == 1
        for neighbor in observation.neighbors
    )


def test_conflicts_keep_intended_action_and_resolved_reward() -> None:
    class WorkPolicy(RecordingPolicy):
        def act(self, observation: Observation, legal_actions: ActionMask) -> Action:
            super().act(observation, legal_actions)
            return Action.WORK if Action.WORK in legal_actions else Action.WAIT

    def reward(
        observation: Observation, outcome: ActionOutcome, result: TickResult
    ) -> tuple[RewardComponent, ...]:
        assert result.tick == observation.tick
        return (
            RewardComponent(
                "fixture_wage", 2.0 if outcome.executed is Action.WORK else 0.0
            ),
        )

    simulation = Simulation(
        WorldConfig(10, 10),
        AgentConfig(population=500),
        MarketEconomy(100, MarketState(treasury=2)),
    )
    policy = WorkPolicy()
    episode = PolicyEpisode(simulation, policy, seed=42, learning=True, reward=reward)
    episode.step()
    episode.step()
    work = [
        transition
        for transition in policy.transitions
        if transition.intended is Action.WORK
    ]
    winner, *conflicts = work
    assert winner.executed is Action.WORK and winner.conflict_reason is None
    assert winner.reward_components == (RewardComponent("fixture_wage", 2.0),)
    assert conflicts
    for transition in conflicts:
        assert transition.executed is Action.WAIT
        assert transition.conflict_reason == "insufficient treasury funds"
        assert transition.reward_components == (RewardComponent("fixture_wage", 0.0),)
        assert Action.WORK in transition.legal_actions
        assert Action.WORK not in transition.next_legal_actions


def test_death_completes_immediately_and_dead_agents_have_no_next_decision() -> None:
    class RestFirstTick(RecordingPolicy):
        def act(self, observation: Observation, legal_actions: ActionMask) -> Action:
            super().act(observation, legal_actions)
            if observation.tick == 0 and observation.agent.id != 0:
                return Action.REST
            return Action.WAIT

    simulation = Simulation(agents=AgentConfig(population=10, initial_energy=2))
    policy = RestFirstTick()
    episode = PolicyEpisode(simulation, policy, seed=42, learning=True)
    assert episode.step().deaths == (0,)
    (dead,) = policy.transitions
    assert (
        dead.observation.agent.id == 0 and dead.terminal_reason is TerminalReason.DEATH
    )
    assert dead.next_observation is None and dead.next_legal_actions == ()

    assert episode.step().stop_reason is StopReason.EXTINCTION
    assert (1, 0) not in policy.decisions
    assert len(policy.transitions) == 19
    terminals = [
        transition
        for transition in policy.transitions
        if transition.terminal_reason is not None
    ]
    assert {transition.observation.agent.id for transition in terminals} == set(
        range(10)
    )
    assert all(
        transition.terminal_reason is TerminalReason.DEATH for transition in terminals
    )


def test_time_limit_flushes_survivor_transitions_without_bootstrap() -> None:
    simulation = Simulation(
        agents=AgentConfig(
            population=10, duration=100, energy_cap=201, initial_energy=201
        )
    )
    policy = RecordingPolicy()
    episode = PolicyEpisode(simulation, policy, seed=42, learning=True)
    for _ in range(100):
        tick = episode.step()
    assert tick.stop_reason is StopReason.TIME_LIMIT and tick.deaths == ()
    assert len(policy.transitions) == 1000
    for transition in policy.transitions[-10:]:
        assert transition.observation.tick == 99
        assert transition.terminal_reason is TerminalReason.TIME_LIMIT
        assert (
            transition.next_observation is None and transition.next_legal_actions == ()
        )


def test_frozen_episode_skips_learning_and_preserves_imported_state() -> None:
    def unused_reward(*_: object) -> tuple[RewardComponent, ...]:
        pytest.fail("frozen episodes must skip reward calculation")

    policy = RecordingPolicy()
    policy.import_state({"learned": 12})
    config = AgentConfig(population=10, initial_energy=2)
    episode = PolicyEpisode(
        Simulation(agents=config), policy, seed=20, reward=unused_reward
    )
    assert episode.step().stop_reason is StopReason.EXTINCTION
    assert policy.transitions == [] and policy.export_state() == {"learned": 12}
    learned = PolicyEpisode(Simulation(agents=config), policy, seed=21, learning=True)
    learned.step()
    assert policy.seeds == [20, 21] and policy.export_state() == {"learned": 22}


def test_random_reset_rewinds_episode_stream_and_has_no_learned_state() -> None:
    simulation = Simulation(agents=AgentConfig(population=10))
    snapshot = simulation.snapshot()
    observation = observe(
        snapshot.tick, snapshot.agents[0], snapshot.world, snapshot.market
    )
    legal = (Action.MOVE_NORTH, Action.MOVE_EAST, Action.WAIT)
    policy = RandomPolicy(41)
    initial = [policy.act(observation, legal) for _ in range(10)]
    policy.reset(41)
    assert [policy.act(observation, legal) for _ in range(10)] == initial
    assert policy.export_state() == {}
    policy.import_state({})
    with pytest.raises(ValueError, match="no learned state"):
        policy.import_state({"learned": 1})


def test_illegal_action_leaves_physical_state_and_closes_episode() -> None:
    class InvalidPolicy(RecordingPolicy):
        def act(self, observation: Observation, legal_actions: ActionMask) -> Action:
            return Action.HARVEST

    simulation = Simulation(agents=AgentConfig(population=10))
    initial = simulation.snapshot()
    episode = PolicyEpisode(simulation, InvalidPolicy(), seed=42, learning=True)
    with pytest.raises(PolicyActionError, match="selected illegal action"):
        episode.step()
    assert simulation.snapshot() == initial
    with pytest.raises(RuntimeError, match="episode failed"):
        episode.step()


def test_an_external_step_cannot_skip_a_pending_transition() -> None:
    simulation = Simulation(agents=AgentConfig(population=10))
    policy = RecordingPolicy()
    episode = PolicyEpisode(simulation, policy, seed=42, learning=True)
    episode.step()
    simulation.step(lambda snapshot, agent, legal: Action.WAIT)
    externally_advanced = simulation.snapshot()

    with pytest.raises(RuntimeError, match="advanced outside the policy episode"):
        episode.step()

    assert simulation.snapshot() == externally_advanced
    assert policy.transitions == [] and policy.events == ["act"] * 10


def test_learning_callback_failure_does_not_commit_a_staged_tick() -> None:
    class FailingPolicy(RecordingPolicy):
        def learn(self, transition: Transition) -> None:
            super().learn(transition)
            raise RuntimeError("fixture rejected transition")

    simulation = Simulation.with_market(
        agents=AgentConfig(population=10, initial_energy=2)
    )
    initial = simulation.snapshot()
    policy = FailingPolicy()
    episode = PolicyEpisode(simulation, policy, seed=42, learning=True)
    with pytest.raises(RuntimeError, match="fixture rejected transition"):
        episode.step()
    assert simulation.snapshot() == initial and simulation.stop_reason is None
    with pytest.raises(RuntimeError, match="episode failed"):
        episode.step()
    assert len(policy.transitions) == 1
