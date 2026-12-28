import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from swarmlab.experiment import ExperimentConfig, PolicyKind, RunMode
from swarmlab.simulation.agents import Action, AgentConfig
from swarmlab.simulation.checkpoints import (
    BuildProvenance,
    SeedManifest,
    TrainingCheckpoint,
    TrainingPlan,
    save_checkpoint,
)
from swarmlab.simulation.events import EventKind, Multiplier, ScheduledEvent
from swarmlab.simulation.metrics import MetricsCollector
from swarmlab.simulation.q_learning import QLearningPolicy
from swarmlab.simulation.randomness import MAX_ROOT_SEED
from swarmlab.simulation.scheduler import Simulation
from swarmlab.simulation.world import WorldConfig
from swarmlab.storage import repository as persistence
from swarmlab.storage.artifacts import (
    MAX_SNAPSHOT_BYTES,
    ArtifactKind,
    ArtifactUnavailable,
)
from swarmlab.storage.maintenance import copy_store
from swarmlab.storage.repository import (
    Conflict,
    IncompatibleCheckpoint,
    Repository,
    RunStatus,
    SnapshotBudgetExceeded,
)
from swarmlab.storage.schema import SCHEMA_V1


def scenario(
    *,
    seed: int = MAX_ROOT_SEED,
    population: int = 10,
    policy: PolicyKind = PolicyKind.RANDOM,
) -> ExperimentConfig:
    return ExperimentConfig(
        WorldConfig(10, 11, seed),
        AgentConfig(population=population, duration=100),
        policy,
    )


def measured(config: ExperimentConfig):
    simulation = Simulation.with_market(config.world, config.agents)
    initial = simulation.snapshot()
    metrics = MetricsCollector(initial, config.agents.duration, snapshot_every=1)
    return initial, metrics.record(simulation.step(lambda *_: Action.WAIT))


def test_interrupted_store_copy_cannot_initialize_as_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = Repository(tmp_path / "source")
    source.create_experiment("Preserved", scenario())
    destination = tmp_path / "copy"
    rename = Path.rename

    def interrupt(path: Path, target: Path) -> Path:
        if target == destination / source.database.name:
            raise OSError("test interruption after artifact publication")
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", interrupt)
    with pytest.raises(OSError, match="test interruption"):
        copy_store(tmp_path / "source", destination)
    assert (destination / "files").is_dir()
    assert not (destination / source.database.name).exists()
    with pytest.raises(ValueError, match="store copy was interrupted"):
        Repository(destination)
    assert len(source.experiments()) == 1


def test_v1_library_migration_preserves_existing_experiment_and_run(
    tmp_path: Path,
) -> None:
    record = json.dumps(scenario().record(), sort_keys=True, separators=(",", ":"))
    digest = sha256(record.encode()).hexdigest()
    experiment_id, run_id = "a" * 32, "b" * 32
    with (
        closing(sqlite3.connect(tmp_path / "swarmlab.sqlite3")) as connection,
        connection,
    ):
        for statement in SCHEMA_V1:
            connection.execute(statement)
        connection.execute("PRAGMA user_version=1")
        connection.execute(
            "INSERT INTO experiments VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                1,
                experiment_id,
                "Original",
                record,
                digest,
                "2026-12-13",
                str(MAX_ROOT_SEED),
                "random",
                10,
                100,
            ),
        )
        connection.execute(
            "INSERT INTO runs (id,experiment_id,seed,mode,provenance,target_ticks,"
            "status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                run_id,
                experiment_id,
                str(MAX_ROOT_SEED),
                "baseline_evaluation",
                "{}",
                100,
                "queued",
                "2026-12-13",
                "2026-12-13",
            ),
        )

    for kind in ArtifactKind:
        (tmp_path / "files" / kind.value).mkdir(parents=True)
    backup = tmp_path.parent / (tmp_path.name + "-backup")
    restored = tmp_path.parent / (tmp_path.name + "-restored")
    assert copy_store(tmp_path, backup) == []
    assert copy_store(backup, restored) == []
    for root in (tmp_path, backup, restored):
        with closing(sqlite3.connect(root / "swarmlab.sqlite3")) as connection:
            assert connection.execute("PRAGMA user_version").fetchone() == (1,)

    repository = Repository(restored)
    head = repository.library_experiment(experiment_id)
    assert head.experiment.config_sha256 == digest
    assert head.state == "active" and head.active_run_id == run_id
    assert repository.run(run_id).experiment_id == experiment_id
    assert repository.trace(run_id)["state"] == "unavailable"
    assert repository.library_runs(experiment_id)[0].id == run_id


def test_migration_and_unicode_round_trip(tmp_path: Path) -> None:
    repo = Repository(tmp_path)
    events = (ScheduledEvent("dry", EventKind.SCARCITY, 1, 2, Multiplier(2, 4)),)
    created = repo.create_experiment(
        "  تجربة 湿地  ", replace(scenario(), events=events)
    )
    assert created.name == "تجربة 湿地"
    assert created.config["seed"] == str(MAX_ROOT_SEED)
    assert created.config["events"][0]["regeneration"] == {
        "numerator": 1,
        "denominator": 2,
    }
    reopened = Repository(tmp_path)
    assert reopened.experiment(created.id) == created
    assert reopened.experiments(after=created.ordinal) == []
    with closing(sqlite3.connect(repo.database)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (3,)
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        conn.execute("PRAGMA user_version=99")
    with pytest.raises(ValueError, match="schema version"):
        Repository(tmp_path)


def test_run_samples_and_initial_snapshot_persist_in_order(tmp_path: Path) -> None:
    repo = Repository(tmp_path)
    config = scenario()
    experiment = repo.create_experiment("Durable", config)
    provenance = BuildProvenance.capture(source_revision="fixture-revision")
    run = repo.enqueue(experiment.id, RunMode.BASELINE, provenance=provenance)
    assert run.status is RunStatus.QUEUED and run.last_committed_tick is None
    assert run.provenance["source_revision"] == "fixture-revision"
    with pytest.raises(Conflict):
        repo.commit_sample(run.id, measured(config)[1])
    repo.transition(run.id, RunStatus.RUNNING)
    initial, sample = measured(config)
    repo.commit_initial(run.id, initial)
    assert repo.commit_sample(run.id, sample).last_committed_tick == 0
    with pytest.raises(Conflict, match="contiguous"):
        repo.commit_sample(run.id, sample)
    persisted = Repository(tmp_path)
    assert persisted.metrics(run.id)[0][1]["survival"]["denominator"] == 10
    assert persisted.metrics(run.id, after=0) == []
    snapshots = persisted.snapshots(run.id)
    assert [index for index, _ in snapshots] == [-1, 0]
    assert persisted.read_snapshot(snapshots[0][1])["tick"] is None
    assert persisted.read_snapshot(snapshots[1][1])["completedTicks"] == 1
    assert (
        persisted.transition(run.id, RunStatus.CANCELLED, "fixture").terminal_reason
        == "fixture"
    )
    with pytest.raises(Conflict):
        persisted.transition(run.id, RunStatus.RUNNING)


def test_durable_snapshot_budget_rejects_publication_before_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = Repository(tmp_path)
    config = scenario()
    run = repo.enqueue(repo.create_experiment("Budget", config).id, RunMode.BASELINE)
    repo.transition(run.id, RunStatus.RUNNING)
    initial, sample = measured(config)
    repo.commit_initial(run.id, initial)
    monkeypatch.setattr(persistence, "MAX_RUN_SNAPSHOTS", 1)

    with pytest.raises(SnapshotBudgetExceeded, match="stored snapshot limit"):
        repo.commit_sample(run.id, sample)

    assert repo.run(run.id).last_committed_tick is None
    assert repo.metrics(run.id) == []
    assert [tick for tick, _ in repo.snapshots(run.id)] == [-1]
    assert repo.reconcile() == []
    assert (
        repo.commit_sample(run.id, replace(sample, snapshot=None)).last_committed_tick
        == 0
    )


def test_rollback_does_not_expose_partial_progress_and_reports_orphan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = Repository(tmp_path)
    config = scenario()
    run = repo.enqueue(repo.create_experiment("Rollback", config).id, RunMode.BASELINE)
    repo.transition(run.id, RunStatus.RUNNING)
    _, sample = measured(config)

    def fail(*args: object) -> None:
        with closing(sqlite3.connect(repo.database)) as reader:
            assert reader.execute("SELECT count(*) FROM artifacts").fetchone() == (0,)
            assert reader.execute(
                "SELECT last_committed_tick FROM runs"
            ).fetchone() == (None,)
        raise OSError("injected failure after publication")

    with monkeypatch.context() as patch:
        patch.setattr(persistence, "_insert_artifact", fail)
        with pytest.raises(OSError, match="injected"):
            repo.commit_sample(run.id, sample)
    assert repo.run(run.id).last_committed_tick is None
    assert repo.metrics(run.id) == repo.snapshots(run.id) == []
    (orphan,) = repo.reconcile()
    assert orphan.reason == "orphan"
    assert (repo.artifacts.root / orphan.key).is_file()
    assert repo.commit_sample(run.id, sample).last_committed_tick == 0


def test_missing_corrupt_and_unsafe_artifacts_are_reported(tmp_path: Path) -> None:
    repo = Repository(tmp_path)
    config = scenario()
    run = repo.enqueue(repo.create_experiment("Integrity", config).id, RunMode.BASELINE)
    repo.transition(run.id, RunStatus.RUNNING)
    initial, sample = measured(config)
    repo.commit_initial(run.id, initial)
    repo.commit_sample(run.id, sample)
    (_, missing), (_, corrupt) = repo.snapshots(run.id)
    (repo.artifacts.root / missing.key).unlink()
    (repo.artifacts.root / corrupt.key).write_bytes(b"x" * corrupt.size)
    for ref, reason in (
        (missing, "missing"),
        (corrupt, "corrupt"),
        (replace(corrupt, key="../other.json"), "unsafe_path"),
    ):
        with pytest.raises(ArtifactUnavailable) as raised:
            repo.read_snapshot(ref)
        assert raised.value.reason == reason
    assert {issue.reason for issue in repo.reconcile()} == {"missing", "corrupt"}
    with pytest.raises(ValueError, match="byte limit"):
        repo.artifacts.publish(ArtifactKind.SNAPSHOT, b"x" * (MAX_SNAPSHOT_BYTES + 1))


@pytest.mark.parametrize(("episodes", "schema"), [(1, 1), (1000, 2)])
def test_checkpoint_catalog_round_trip_and_seed_compatibility(
    tmp_path: Path, episodes: int, schema: int
) -> None:
    source = tmp_path / "checkpoint.json"
    plan = TrainingPlan(
        agents=scenario().agents,
        seeds=SeedManifest(
            training=tuple(range(10, 10 + episodes)), tuning=(5,), held_out=(6,)
        ),
    )
    artifact = TrainingCheckpoint(
        plan, BuildProvenance.capture(), QLearningPolicy(10).export_table_bytes()
    )
    save_checkpoint(source, artifact)
    repo = Repository(tmp_path / "local")
    registered = repo.import_checkpoint(source)
    assert registered.versions["schema"] == schema
    assert registered.completed_episodes == episodes
    assert registered.id != registered.artifact_id
    assert registered.table_sha256 == artifact.table_sha256
    source.unlink()
    reopened = Repository(tmp_path / "local")
    assert [entry.id for entry in reopened.checkpoints()] == [registered.id]
    assert reopened.checkpoint(registered.id) == registered
    compatible = reopened.create_experiment(
        "Q", scenario(seed=6, policy=PolicyKind.Q_LEARNING)
    )
    queued = reopened.enqueue(
        compatible.id, RunMode.FROZEN, checkpoint_id=registered.id
    )
    assert queued.checkpoint_id == registered.id and queued.mode is RunMode.FROZEN
    incompatible = reopened.create_experiment(
        "Different population",
        scenario(seed=6, population=11, policy=PolicyKind.Q_LEARNING),
    )
    with pytest.raises(IncompatibleCheckpoint, match="population"):
        reopened.enqueue(incompatible.id, RunMode.FROZEN, checkpoint_id=registered.id)
    with pytest.raises(IncompatibleCheckpoint, match="adaptation seed"):
        reopened.enqueue(
            compatible.id, RunMode.ADAPTATION, checkpoint_id=registered.id, epsilon=0.25
        )


def test_concurrent_duplicate_tick_has_one_commit(tmp_path: Path) -> None:
    repo = Repository(tmp_path)
    config = scenario()
    run = repo.enqueue(
        repo.create_experiment("Concurrent", config).id, RunMode.BASELINE
    )
    repo.transition(run.id, RunStatus.RUNNING)
    _, sample = measured(config)

    def commit(_: int) -> bool:
        try:
            repo.commit_sample(run.id, sample)
        except Conflict:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(commit, range(2))) == [False, True]
    assert len(repo.metrics(run.id)) == len(repo.snapshots(run.id)) == 1
    assert not repo.reconcile()


def test_snapshot_and_metric_cohorts_must_match_the_run(tmp_path: Path) -> None:
    repo = Repository(tmp_path)
    config = scenario()
    run = repo.enqueue(repo.create_experiment("Scenario", config).id, RunMode.BASELINE)
    repo.transition(run.id, RunStatus.RUNNING)
    initial, _ = measured(replace(config, world=replace(config.world, width=12)))
    with pytest.raises(ValueError, match="scenario"):
        repo.commit_initial(run.id, initial)
    _, sample = measured(scenario(population=11))
    with pytest.raises(ValueError, match="cohort"):
        repo.commit_sample(run.id, replace(sample, snapshot=None))
    assert repo.run(run.id).last_committed_tick is None


def test_completion_requires_matching_terminal_measurements(tmp_path: Path) -> None:
    repo = Repository(tmp_path)
    config = replace(scenario(), agents=replace(scenario().agents, initial_energy=2))
    run = repo.enqueue(
        repo.create_experiment("Completion", config).id, RunMode.BASELINE
    )
    repo.transition(run.id, RunStatus.RUNNING)
    with pytest.raises(Conflict, match="committed terminal"):
        repo.transition(run.id, RunStatus.COMPLETED, "time_limit")
    repo.commit_sample(run.id, measured(config)[1])
    with pytest.raises(Conflict, match="incompatible"):
        repo.transition(run.id, RunStatus.COMPLETED, "time_limit")
    assert (
        repo.transition(run.id, RunStatus.COMPLETED, "extinction").status
        is RunStatus.COMPLETED
    )
