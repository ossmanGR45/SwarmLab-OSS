import json
import struct
from base64 import b64decode, b64encode
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import pytest

from swarmlab.cli import run_baseline
from swarmlab.simulation import checkpoints
from swarmlab.simulation.agents import AgentConfig
from swarmlab.simulation.baselines import BaselinePolicy
from swarmlab.simulation.checkpoints import (
    MAX_CHECKPOINT_BYTES,
    BuildProvenance,
    SeedManifest,
    TrainingCheckpoint,
    TrainingPlan,
    load_checkpoint,
    save_checkpoint,
)
from swarmlab.simulation.episode import PolicyEpisode
from swarmlab.simulation.q_learning import (
    Q_TABLE_BYTES,
    QLearningConfig,
    QLearningPolicy,
)
from swarmlab.simulation.randomness import MAX_ROOT_SEED
from swarmlab.simulation.rewards import QLearningReward
from swarmlab.simulation.scheduler import Simulation
from swarmlab.simulation.training import RunMode, TrainingResult, adapt, evaluate, train
from swarmlab.simulation.world import WorldConfig


@pytest.fixture(scope="module")
def trained() -> TrainingResult:
    plan = TrainingPlan(
        width=10,
        height=11,
        agents=AgentConfig(population=10, duration=100),
        seeds=SeedManifest(
            training=(4, 5, MAX_ROOT_SEED), tuning=(6,), held_out=(7, 8)
        ),
    )
    return train(plan)


@pytest.fixture
def saved(tmp_path: Path, trained: TrainingResult) -> Path:
    path = tmp_path / "training.json"
    save_checkpoint(path, trained.checkpoint)
    return path


def test_schedule_endpoints_and_single_episode() -> None:
    assert len(TrainingPlan().epsilon_schedule()) == 20
    assert TrainingPlan().epsilon_schedule()[0] == 1.0
    assert TrainingPlan().epsilon_schedule()[-1] == 0.05
    assert TrainingPlan(seeds=SeedManifest(training=(1,))).epsilon_schedule() == (1.0,)
    custom = TrainingPlan(
        seeds=SeedManifest(training=(1, 2, 3)),
        learning=QLearningConfig(epsilon=0.75),
        epsilon_end=0.25,
    )
    assert custom.epsilon_schedule() == (0.75, 0.5, 0.25)


@pytest.mark.parametrize(
    "seeds", [(), tuple(range(1001)), (1, 1), (-1,), (True,), (1 << 64,)]
)
def test_training_roots_are_bounded_distinct_unsigned_integers(
    seeds: tuple[int, ...],
) -> None:
    with pytest.raises(ValueError):
        SeedManifest(training=seeds)


@pytest.mark.parametrize(
    ("training", "tuning", "held_out"),
    [((1,), (1,), ()), ((1,), (), (1,)), ((1,), (2,), (2,)), ((1,), (), (2, 2))],
)
def test_seed_groups_are_disjoint(
    training: tuple[int, ...], tuning: tuple[int, ...], held_out: tuple[int, ...]
) -> None:
    with pytest.raises(ValueError, match="unique"):
        SeedManifest(training, tuning, held_out)


@pytest.mark.parametrize(
    ("episodes", "schema"), [(20, 1), (50, 1), (51, 2), (100, 2), (500, 2), (1000, 2)]
)
def test_schedule_dispatch_and_checkpoint_versions(
    tmp_path: Path, episodes: int, schema: int
) -> None:
    # Exercise the real schedule loop without running a study or learning Q-values.
    plan = TrainingPlan(
        agents=AgentConfig(population=10, duration=100),
        seeds=SeedManifest(training=tuple(range(episodes)), held_out=(2000,)),
    )
    with patch("swarmlab.simulation.training._run_episode", autospec=True) as episode:
        result = train(plan)
    assert len(result.episodes) == episodes
    assert [call.args[0].root_seed for call in episode.call_args_list] == list(
        range(episodes)
    )
    assert [call.args[-1] for call in episode.call_args_list] == list(
        plan.epsilon_schedule()
    )
    assert plan.epsilon_schedule()[0] == 1.0
    assert plan.epsilon_schedule()[-1] == 0.05

    path = tmp_path / "schedule.json"
    save_checkpoint(path, result.checkpoint)
    document = json.loads(path.read_bytes())
    assert document["schema_version"] == schema
    assert document["completed_episodes"] == episodes
    restored = load_checkpoint(path)
    assert restored == result.checkpoint
    if episodes == 1000:
        assert evaluate(restored, 2000) == evaluate(result.checkpoint, 2000)
        for field, invalid, reason in (
            ("completed_episodes", 999, "completed training schedule"),
            ("epsilon_schedule", document["epsilon_schedule"][:-1], "epsilon schedule"),
            (
                "seeds",
                {**document["seeds"], "training": list(map(str, range(1001)))},
                "episode seeds",
            ),
        ):
            with pytest.raises(ValueError, match=reason):
                checkpoints.decode_checkpoint(
                    json.dumps({**document, field: invalid}).encode()
                )
    document["schema_version"] = 3 - schema
    with pytest.raises(ValueError, match="schema version"):
        checkpoints.decode_checkpoint(json.dumps(document).encode())


def test_long_schedule_limits() -> None:
    seeds = SeedManifest(training=tuple(range(1000)))
    TrainingPlan(agents=AgentConfig(population=50, duration=100), seeds=seeds)
    with pytest.raises(ValueError, match="planned agent-tick limit"):
        TrainingPlan(agents=AgentConfig(population=50, duration=101), seeds=seeds)
    with pytest.raises(ValueError, match="unique"):
        SeedManifest(training=seeds.training, held_out=(999,))


def test_planned_workload_uses_full_horizon() -> None:
    agents = AgentConfig(population=500, duration=10_000)
    TrainingPlan(agents=agents, seeds=SeedManifest(training=(1,)))
    with pytest.raises(ValueError, match="planned agent-tick limit"):
        TrainingPlan(agents=agents, seeds=SeedManifest(training=(1, 2)))


def test_training_carries_learned_state_across_fresh_worlds(
    trained: TrainingResult,
) -> None:
    plan = trained.checkpoint.plan
    independent = QLearningPolicy(plan.agents.population, plan.learning)
    reward = QLearningReward(plan.agents.energy_cap)
    for seed, epsilon in zip(plan.seeds.training, plan.epsilon_schedule(), strict=True):
        simulation = Simulation.with_market(
            WorldConfig(plan.width, plan.height, seed), plan.agents
        )
        independent.set_epsilon(epsilon)
        episode = PolicyEpisode(
            simulation, independent, seed=seed, learning=True, reward=reward
        )
        while simulation.stop_reason is None:
            episode.step()
    assert trained.checkpoint.table_bytes == independent.export_table_bytes()
    assert any(trained.checkpoint.table_bytes)
    assert len({report.initial_state_sha256 for report in trained.episodes}) == 3
    assert [report.seed for report in trained.episodes] == [
        "4",
        "5",
        str(MAX_ROOT_SEED),
    ]
    assert [report.epsilon for report in trained.episodes] == list(
        plan.epsilon_schedule()
    )


def test_byte_exact_checkpoint_round_trip_and_frozen_replay(
    trained: TrainingResult, saved: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    restored = load_checkpoint(saved)
    assert restored == trained.checkpoint
    manifest = json.loads(saved.read_bytes())
    assert manifest["tables"]["dtype"] == "<f4"
    assert manifest["tables"]["shape"] == [10, 216, 11]
    assert manifest["seeds"]["training"][-1] == str(MAX_ROOT_SEED)

    def unexpected_learn(*args: object) -> None:
        pytest.fail("a frozen episode delivered a learning callback")

    monkeypatch.setattr(QLearningPolicy, "learn", unexpected_learn)
    first = evaluate(trained.checkpoint, 7)
    repeat = evaluate(restored, 7)
    assert first == repeat
    assert first.mode is RunMode.FROZEN_EVALUATION and first.epsilon == 0.0
    assert first.input_table_sha256 == first.final_table_sha256 == restored.table_sha256
    assert load_checkpoint(saved).table_bytes == trained.checkpoint.table_bytes


def test_frozen_evaluation_checks_exact_table_bytes(
    trained: TrainingResult, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = QLearningPolicy.act

    def corrupt(policy, observation, legal):
        action = original(policy, observation, legal)
        payload = bytearray(policy.export_table_bytes())
        payload[3] = 128  # Negative zero preserves numerical equality.
        policy.import_table_bytes(bytes(payload))
        return action

    monkeypatch.setattr(QLearningPolicy, "act", corrupt)
    with pytest.raises(RuntimeError, match="changed the Q-table bytes"):
        evaluate(trained.checkpoint, 7)


def test_seed_pairings_match_existing_baselines(trained: TrainingResult) -> None:
    checkpoint = trained.checkpoint
    frozen = evaluate(checkpoint, 7, width=13)
    for baseline in BaselinePolicy:
        paired = evaluate(checkpoint, 7, baseline=baseline, width=13)
        legacy = run_baseline(baseline, WorldConfig(13, 11, 7), checkpoint.plan.agents)
        assert paired.mode is RunMode.BASELINE_EVALUATION
        assert (
            paired.initial_state_sha256
            == frozen.initial_state_sha256
            == legacy["initial_state_sha256"]
        )
        assert paired.ticks_executed == legacy["measurements"]["ticks_executed"]
    with pytest.raises(ValueError, match="population"):
        evaluate(checkpoint, 7, agents=replace(checkpoint.plan.agents, population=11))
    for seed in (4, 6, 10):
        with pytest.raises(ValueError, match="seed"):
            evaluate(checkpoint, seed)


def test_adaptation_learns_from_a_copy(trained: TrainingResult) -> None:
    checkpoint = trained.checkpoint
    frozen = evaluate(checkpoint, 7)
    report = adapt(checkpoint, 9, epsilon=0.5)
    assert report.mode is RunMode.ONLINE_ADAPTATION
    assert report.seed == "9" and report.epsilon == 0.5
    assert (
        report.input_table_sha256
        == checkpoint.table_sha256
        != report.final_table_sha256
    )
    assert evaluate(checkpoint, 7) == frozen
    for seed in (4, 6, 7):
        with pytest.raises(ValueError, match="seed"):
            adapt(checkpoint, seed, epsilon=0.5)


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        (("schema_version",), True, "schema version"),
        (("schema_version",), 3, "schema version"),
        (("versions", "world_ruleset"), 2, "world_ruleset version"),
        (("versions", "algorithm"), 2, "algorithm version"),
        (("versions", "encoding"), 2, "encoding version"),
        (("versions", "reward"), 2, "reward version"),
        (("versions", "rng"), 2, "rng version"),
        (("action_ids",), ["wait"], "action order"),
        (("tables", "dtype"), ">f4", "dtype or shape"),
        (("tables", "shape"), [10.0, 216, 11], "dtype or shape"),
        (("tables", "shape"), [10, 11, 216], "dtype or shape"),
        (("tables", "sha256"), "0" * 64, "hash mismatch"),
        (("tables", "base64"), "====", "payload"),
        (("seeds", "training"), ["4", "05", "7"], "decimal text"),
        (("seeds", "training"), ["4", "5", "7"], "unique"),
        (("completed_episodes",), 2, "completed training schedule"),
        (("epsilon_schedule",), [1, 0.5, 0.05], "epsilon schedule"),
        (("provenance", "machine"), None, "provenance"),
    ],
)
def test_checkpoint_rejects_incompatible_fields(
    saved: Path, key: tuple[str, ...], value: object, message: str
) -> None:
    document = json.loads(saved.read_bytes())
    target = document if len(key) == 1 else document[key[0]]
    target[key[-1]] = value
    saved.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_checkpoint(saved)


@pytest.mark.parametrize("number", [float("nan"), float("inf"), -float("inf")])
def test_checkpoint_rejects_nonfinite_values_even_with_matching_hash(
    saved: Path, number: float
) -> None:
    document = json.loads(saved.read_bytes())
    tables = document["tables"]
    payload = bytearray(b64decode(tables["base64"]))
    struct.pack_into("<f", payload, len(payload) - 4, number)
    tables["base64"] = b64encode(payload).decode("ascii")
    tables["sha256"] = sha256(payload).hexdigest()
    saved.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ValueError, match="finite"):
        load_checkpoint(saved)


@pytest.mark.parametrize("bad_json", [b"\xff", b'{"a":1,"a":2}', b"[" * 10_000, b"{"])
def test_checkpoint_rejects_invalid_json(saved: Path, bad_json: bytes) -> None:
    saved.write_bytes(bad_json)
    with pytest.raises(ValueError, match="checkpoint JSON"):
        load_checkpoint(saved)


def test_checkpoint_size_limit_and_maximum_population(tmp_path: Path) -> None:
    plan = TrainingPlan(
        agents=AgentConfig(population=500), seeds=SeedManifest(training=(1,))
    )
    payload = b"\x00\x00\x00\x80" + bytes(500 * Q_TABLE_BYTES - 4)
    checkpoint = TrainingCheckpoint(plan, BuildProvenance.capture(), payload)
    path = tmp_path / "maximum.json"
    save_checkpoint(path, checkpoint)
    assert path.stat().st_size < MAX_CHECKPOINT_BYTES
    assert load_checkpoint(path).table_bytes == payload
    learner = QLearningPolicy(500)
    learner.import_table_bytes(payload)
    assert learner.export_table_bytes() == payload
    with path.open("r+b") as stream:
        stream.truncate(MAX_CHECKPOINT_BYTES + 1)
    with pytest.raises(ValueError, match="8 MiB"):
        load_checkpoint(path)


def test_failed_atomic_publication_preserves_previous_checkpoint(
    saved: Path, trained: TrainingResult, monkeypatch: pytest.MonkeyPatch
) -> None:
    previous = saved.read_bytes()

    def failed_replace(source: Path, destination: Path) -> None:
        assert source.parent == destination.parent
        assert load_checkpoint(source) == trained.checkpoint
        raise OSError("replace failed")

    monkeypatch.setattr(checkpoints.os, "replace", failed_replace)
    with pytest.raises(OSError, match="replace failed"):
        save_checkpoint(saved, trained.checkpoint)
    assert saved.read_bytes() == previous
    assert list(saved.parent.iterdir()) == [saved]
