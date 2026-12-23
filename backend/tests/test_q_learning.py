from dataclasses import replace
from itertools import product
from typing import cast

import pytest

from swarmlab.simulation.agents import Action, AgentConfig, AgentState
from swarmlab.simulation.economy import MarketState
from swarmlab.simulation.episode import PolicyEpisode
from swarmlab.simulation.policy import (
    ActionMask,
    Neighbor,
    Observation,
    RewardComponent,
    TerminalReason,
    Transition,
)
from swarmlab.simulation.q_learning import (
    Q_STATE_COUNT,
    QLearningConfig,
    QLearningPolicy,
    encode_observation,
)
from swarmlab.simulation.rewards import QLearningReward
from swarmlab.simulation.scheduler import Simulation


def observation(
    *,
    agent_id: int = 0,
    energy: int = 1,
    food: int = 0,
    nearby: int = 0,
    money: int = 0,
    in_range: bool = True,
) -> Observation:
    position = (5, 5) if in_range else (6, 6)
    agent = AgentState(agent_id, position, energy, money, food=food)
    return Observation(0, agent, nearby, (), (5, 5), MarketState())


def terminal(obs: Observation, action: Action, reward: float) -> Transition:
    return Transition(
        obs,
        (action, Action.WAIT) if action is not Action.WAIT else (action,),
        action,
        action,
        None,
        (RewardComponent("fixture", reward),),
        terminal_reason=TerminalReason.DEATH,
    )


def test_encoding_maps_every_bucket_combination_into_one_unique_row() -> None:
    observations = (
        observation(
            energy=energy, food=food, nearby=nearby, money=money, in_range=in_range
        )
        for energy, food, nearby, money, in_range in product(
            (1, 26, 51, 76), (0, 1, 3), (0, 1, 5), (0, 3, 10), (True, False)
        )
    )
    assert [encode_observation(obs) for obs in observations] == list(
        range(Q_STATE_COUNT)
    )


@pytest.mark.parametrize(
    ("field", "cutoff", "stride"),
    [
        ("energy", 25, 54),
        ("energy", 50, 54),
        ("energy", 75, 54),
        ("food", 0, 18),
        ("food", 2, 18),
        ("nearby", 0, 6),
        ("nearby", 4, 6),
        ("money", 2, 2),
        ("money", 9, 2),
    ],
)
def test_encoding_bucket_boundaries(field: str, cutoff: int, stride: int) -> None:
    before = encode_observation(observation(**{field: cutoff}))
    after = encode_observation(observation(**{field: cutoff + 1}))
    assert after - before == stride


def test_encoding_sums_local_stock_and_uses_geographic_market_range() -> None:
    base = replace(observation(nearby=1), market=MarketState(0, 0, 0))
    cardinal = replace(base, agent=replace(base.agent, position=(5, 4)))
    assert encode_observation(base) == encode_observation(cardinal) == 6
    nearby = replace(
        cardinal,
        neighbors=(
            Neighbor(Action.MOVE_NORTH, (5, 3), 3),
            Neighbor(Action.MOVE_WEST, (4, 4), 1),
        ),
    )
    assert encode_observation(nearby) == 12
    diagonal = replace(nearby, agent=replace(nearby.agent, position=(4, 4)))
    assert encode_observation(diagonal) == 13
    assert encode_observation(replace(nearby, market=None)) == 13


def test_masked_bellman_update_uses_intended_action_and_independent_tables() -> None:
    policy = QLearningPolicy(2, QLearningConfig(alpha=0.5, gamma=0.5, epsilon=0))
    before, after = observation(), observation(energy=26)
    previous_row, next_row = encode_observation(before), encode_observation(after)
    policy.learn(terminal(before, Action.WORK, 4.0))
    policy.learn(terminal(after, Action.HARVEST, 200.0))
    policy.learn(terminal(after, Action.REST, 12.0))
    policy.learn(terminal(after, Action.WAIT, -20.0))
    transition = Transition(
        before,
        (Action.WORK, Action.WAIT),
        Action.WORK,
        Action.WAIT,
        "job taken",
        (RewardComponent("first", 0.25), RewardComponent("second", 0.75)),
        next_observation=after,
        next_legal_actions=(Action.REST, Action.WAIT),
    )
    policy.learn(transition)
    assert policy.q_value(0, next_row, Action.HARVEST) == 100.0
    assert policy.q_value(0, previous_row, Action.WORK) == 3.0
    assert policy.q_value(0, previous_row, Action.WAIT) == 0.0
    assert policy.q_value(1, previous_row, Action.WORK) == 0.0

    policy.learn(replace(transition, next_legal_actions=(Action.WAIT,)))
    assert policy.q_value(0, previous_row, Action.WORK) == -0.5


@pytest.mark.parametrize("reason", list(TerminalReason))
def test_terminal_update_omits_bootstrap(reason: TerminalReason) -> None:
    policy = QLearningPolicy(1, QLearningConfig(alpha=0.5, gamma=1.0))
    before, after = observation(), observation(energy=76)
    policy.learn(terminal(before, Action.WAIT, 4))
    policy.learn(terminal(after, Action.WAIT, 100))
    policy.learn(replace(terminal(before, Action.WAIT, -10), terminal_reason=reason))
    assert policy.q_value(0, encode_observation(before), Action.WAIT) == -4.0


def test_greedy_choice_respects_mask_and_breaks_ties_in_action_order() -> None:
    obs = observation()
    policy = QLearningPolicy(1, QLearningConfig(alpha=1, epsilon=0))
    policy.learn(terminal(obs, Action.HARVEST, 100))
    legal = (Action.WAIT, Action.MOVE_NORTH, Action.MOVE_EAST)
    assert policy.act(obs, legal) is Action.MOVE_NORTH
    policy.learn(terminal(obs, Action.WAIT, 0.5))
    assert policy.act(obs, legal) is Action.WAIT


def test_alpha_one_replaces_even_a_much_larger_previous_value() -> None:
    obs = observation()
    policy = QLearningPolicy(1, QLearningConfig(alpha=1))
    policy.learn(terminal(obs, Action.WAIT, float(2**80)))
    policy.learn(terminal(obs, Action.WAIT, 1.0))
    assert policy.q_value(0, encode_observation(obs), Action.WAIT) == 1.0


def test_full_exploration_is_seeded_and_independent_per_agent() -> None:
    first, second = observation(), observation(agent_id=1)
    legal = (Action.MOVE_EAST, Action.WAIT, Action.REST)
    policy = QLearningPolicy(2)
    policy.reset(42)
    sequence = [policy.act(second, legal) for _ in range(24)]
    assert set(sequence) == set(legal)
    policy.reset(42)
    for predicted in sequence:
        assert policy.act(first, legal) in legal
        assert policy.act(first, legal) in legal
        assert policy.act(second, legal) is predicted
    policy.reset(43)
    assert [policy.act(second, legal) for _ in range(24)] != sequence
    policy.set_epsilon(0)
    assert all(policy.act(second, legal) is Action.MOVE_EAST for _ in range(10))


def test_frozen_policy_ignores_epsilon_and_keeps_learned_state() -> None:
    obs = observation()
    training = QLearningPolicy(1)
    training.learn(terminal(obs, Action.WAIT, 4.0))
    saved = training.export_state()
    frozen = QLearningPolicy(1, frozen=True)
    frozen.import_state(saved)
    frozen.reset(42)
    legal: ActionMask = (Action.MOVE_EAST, Action.WAIT)
    assert all(frozen.act(obs, legal) is Action.WAIT for _ in range(24))
    frozen.learn(terminal(obs, Action.MOVE_EAST, 500.0))
    frozen.reset(43)
    assert frozen.export_state() == saved


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("alpha", 0),
        ("alpha", -0.5),
        ("alpha", 1.1),
        ("gamma", -1),
        ("gamma", float("inf")),
        ("epsilon", 1.1),
        ("epsilon", float("nan")),
        ("epsilon", True),
    ],
)
def test_configuration_rejects_out_of_range_values(field: str, value: float) -> None:
    with pytest.raises(ValueError, match=field):
        QLearningConfig(**{field: value})


def test_validation_of_masks_and_learning_input_preserves_tables() -> None:
    policy = QLearningPolicy(2)
    obs = observation()
    initial = policy.export_state()
    with pytest.raises(ValueError, match="legal action mask"):
        policy.act(obs, ())
    with pytest.raises(ValueError, match="previous legal mask"):
        policy.learn(
            replace(terminal(obs, Action.WORK, 1), legal_actions=(Action.WAIT,))
        )
    invalid = replace(terminal(obs, Action.WAIT, 1), terminal_reason=None)
    with pytest.raises(ValueError, match="same agent"):
        policy.learn(replace(invalid, next_observation=observation(agent_id=1)))
    with pytest.raises(ValueError, match="legal action mask"):
        policy.learn(replace(invalid, next_observation=obs))
    with pytest.raises(ValueError, match="finite float32"):
        policy.learn(terminal(obs, Action.WAIT, float("inf")))
    assert policy.export_state() == initial


def test_learned_state_import_checks_version_shape_and_finite_values_atomically() -> (
    None
):
    policy = QLearningPolicy(2)
    policy.learn(terminal(observation(), Action.WAIT, 3.0))
    initial = policy.export_state()
    first, second = cast(tuple[tuple[float, ...], ...], initial["tables"])
    invalid = (
        {**initial, "algorithm_version": "1"},
        {**initial, "encoding_version": 2},
        {**initial, "reward_version": True},
        {**initial, "action_ids": ("wait",)},
        {**initial, "tables": (first,)},
        {**initial, "tables": (first, second[:-1])},
        {**initial, "tables": (first, (float("nan"), *second[1:]))},
        {**initial, "tables": (first, (1e100, *second[1:]))},
    )
    for state in invalid:
        with pytest.raises(ValueError):
            policy.import_state(state)
        assert policy.export_state() == initial


def test_q_policy_trains_through_the_typed_episode_and_keeps_values_on_reset() -> None:
    config = AgentConfig(population=10, initial_energy=2)
    world = Simulation.with_market(agents=config)
    policy = QLearningPolicy(config.population, QLearningConfig(epsilon=0))
    episode = PolicyEpisode(
        world, policy, seed=42, learning=True, reward=QLearningReward(100)
    )
    initial = policy.export_state()
    tick = episode.step()
    assert len(tick.deaths) == config.population
    assert policy.export_state() != initial
    learned = policy.export_state()
    policy.reset(43)
    assert policy.export_state() == learned
