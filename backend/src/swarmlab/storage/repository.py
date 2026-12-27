"""Transactional local experiments, runs, samples and checkpoint catalog."""

import json
import sqlite3
import stat
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from enum import StrEnum
from hashlib import sha256
from pathlib import Path
from typing import Literal
from uuid import uuid4

from swarmlab.experiment import ExperimentConfig, PolicyKind, RunMode
from swarmlab.simulation.checkpoints import (
    CHECKPOINT_SCHEMA_VERSION,
    MAX_CHECKPOINT_BYTES,
    BuildProvenance,
    decode_checkpoint,
)
from swarmlab.simulation.metrics import (
    METRIC_SCHEMA_VERSION,
    AgentActionSample,
    RegrowthTickMetrics,
    Sample,
)
from swarmlab.simulation.q_learning import Q_ENCODING_VERSION, Q_LEARNING_VERSION
from swarmlab.simulation.randomness import RNG_VERSION
from swarmlab.simulation.reporting import canonical_json, state_record
from swarmlab.simulation.rewards import REWARD_VERSION
from swarmlab.simulation.scheduler import Snapshot, StopReason
from swarmlab.simulation.world import WORLD_RULESET_VERSION, WorldConfig

from . import traces
from .artifacts import (
    MAX_SNAPSHOT_BYTES,
    Artifact,
    ArtifactKind,
    ArtifactStore,
    ArtifactUnavailable,
)
from .schema import SCHEMA_V1, SCHEMA_V2, SCHEMA_V3, SCHEMA_VERSION

MAX_RECORD_BYTES = 128 * 1024
MAX_QUEUED_RUNS = 32
MAX_RUN_SNAPSHOTS = 256
MAX_PAGE_ROWS = 201
INCOMPLETE_COPY_MARKER = ".copy-incomplete"


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


class IncompatibleCheckpoint(Conflict):
    pass


class QueueFull(Exception):
    pass


class SnapshotBudgetExceeded(Exception):
    pass


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def terminal(self) -> bool:
        return self in (self.COMPLETED, self.FAILED, self.CANCELLED)


@dataclass(frozen=True, slots=True)
class Experiment:
    ordinal: int
    id: str
    name: str
    config: dict[str, object]
    config_sha256: str
    created_at: str


type CatalogState = Literal["active", "archived", "superseded", "run_variant"]


@dataclass(frozen=True, slots=True)
class LibraryExperiment:
    experiment: Experiment
    state: CatalogState
    current_experiment_id: str
    has_run_history: bool
    active_run_id: str | None


@dataclass(frozen=True, slots=True)
class LibraryRun:
    ordinal: int
    id: str
    policy: PolicyKind
    status: RunStatus
    created_at: str


@dataclass(frozen=True, slots=True)
class RunCatalogEntry(LibraryRun):
    experiment_name: str
    seed: str


_RUN_CATALOG_SELECT = (
    "SELECT r.ordinal,r.id,e.policy,r.status,r.created_at,e.name,r.seed "
    "FROM runs r JOIN experiments e ON e.id=r.experiment_id "
)


def _run_catalog_entry(row: sqlite3.Row) -> RunCatalogEntry:
    return RunCatalogEntry(
        row["ordinal"],
        row["id"],
        PolicyKind(row["policy"]),
        RunStatus(row["status"]),
        row["created_at"],
        row["name"],
        row["seed"],
    )


@dataclass(frozen=True, slots=True)
class Run:
    id: str
    experiment_id: str
    config_sha256: str
    seed: str
    mode: RunMode
    checkpoint_id: str | None
    epsilon: float | None
    provenance: dict[str, object]
    target_ticks: int
    status: RunStatus
    last_committed_tick: int | None
    terminal_reason: str | None
    created_at: str
    updated_at: str
    world: WorldConfig
    population: int


@dataclass(frozen=True, slots=True)
class CheckpointSummary:
    ordinal: int
    id: str
    population: int
    versions: dict[str, object]
    completed_episodes: int
    table_sha256: str
    created_at: str


@dataclass(frozen=True, slots=True)
class Checkpoint(CheckpointSummary):
    artifact_id: str
    provenance: dict[str, object]


@dataclass(frozen=True, slots=True)
class ReconciliationIssue:
    key: str
    reason: str


class Repository:
    def __init__(self, root: Path) -> None:
        if (root / INCOMPLETE_COPY_MARKER).exists():
            raise ValueError("store copy was interrupted; restore to a new directory")
        self.artifacts = ArtifactStore(root / "files")
        self.database = self.artifacts.root.parent / "swarmlab.sqlite3"
        with self._connect(write=True) as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                for statement in SCHEMA_V1:
                    connection.execute(statement)
                version = 1
            if version == 1:
                for statement in SCHEMA_V2:
                    connection.execute(statement)
                version = 2
            if version == 2:
                for statement in SCHEMA_V3:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version = 3")
            elif version != SCHEMA_VERSION:
                raise ValueError("unsupported repository schema version")

    @contextmanager
    def _connect(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database, timeout=5)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            if write:
                connection.execute("BEGIN IMMEDIATE")
            with connection:
                yield connection
        finally:
            connection.close()

    def create_experiment(self, name: str, config: ExperimentConfig) -> Experiment:
        with self._connect(write=True) as connection:
            return self._insert_experiment(connection, name, config)

    @staticmethod
    def _insert_experiment(
        connection: sqlite3.Connection,
        name: str,
        config: ExperimentConfig,
        library_id: str | None = None,
    ) -> Experiment:
        name = name.strip()
        if not 1 <= len(name) <= 120:
            raise ValueError("experiment name must contain 1 to 120 characters")
        record = config.record()
        raw = _encode(record)
        experiment_id, created_at = uuid4().hex, _now()
        digest = sha256(raw).hexdigest()
        cursor = connection.execute(
            "INSERT INTO experiments "
            "(id,name,config,config_sha256,created_at,seed,policy,"
            "population,target_ticks,library_id) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                experiment_id,
                name,
                raw.decode(),
                digest,
                created_at,
                str(config.world.root_seed),
                config.policy.value,
                config.agents.population,
                config.agents.duration,
                library_id or experiment_id,
            ),
        )
        assert cursor.lastrowid is not None
        return Experiment(
            cursor.lastrowid, experiment_id, name, record, digest, created_at
        )

    @staticmethod
    def _active_experiment(
        connection: sqlite3.Connection, experiment_id: str
    ) -> sqlite3.Row:
        row = _required(
            connection,
            "SELECT * FROM experiments WHERE id=?",
            experiment_id,
            "experiment",
        )
        if row["catalog_state"] != "active":
            raise Conflict(
                "Open the current active experiment before making this change."
            )
        return row

    def revise_experiment(
        self, experiment_id: str, name: str, config: ExperimentConfig
    ) -> Experiment:
        with self._connect(write=True) as connection:
            current = self._active_experiment(connection, experiment_id)
            connection.execute(
                "UPDATE experiments SET catalog_state='superseded' WHERE id=?",
                (experiment_id,),
            )
            return self._insert_experiment(
                connection, name, config, current["library_id"]
            )

    def remove_experiment(self, experiment_id: str, *, archive: bool = False) -> None:
        with self._connect(write=True) as connection:
            current = self._active_experiment(connection, experiment_id)
            family = current["library_id"]
            active = connection.execute(
                "SELECT 1 FROM experiments e JOIN runs r ON r.experiment_id=e.id "
                "WHERE e.library_id=? AND r.status IN ('queued','running') LIMIT 1",
                (family,),
            ).fetchone()
            if active:
                raise Conflict(
                    "Finish or cancel the active run before removing this experiment."
                )
            if archive:
                connection.execute(
                    "UPDATE experiments SET catalog_state='archived' WHERE id=?",
                    (experiment_id,),
                )
                return
            history = connection.execute(
                "SELECT 1 FROM experiments e JOIN runs r ON r.experiment_id=e.id "
                "WHERE e.library_id=? LIMIT 1",
                (family,),
            ).fetchone()
            if history:
                raise Conflict(
                    "This experiment has run history. Archive it to keep the results."
                )
            connection.execute("DELETE FROM experiments WHERE library_id=?", (family,))

    def library_experiment(self, experiment_id: str) -> LibraryExperiment:
        with self._connect() as connection:
            connection.execute("BEGIN")
            row = _required(
                connection,
                "SELECT * FROM experiments WHERE id=?",
                experiment_id,
                "experiment",
            )
            family = row["library_id"]
            head = connection.execute(
                "SELECT id FROM experiments WHERE library_id=? "
                "AND catalog_state IN ('active','archived')",
                (family,),
            ).fetchone()
            assert head is not None
            history = connection.execute(
                "SELECT 1 FROM experiments e JOIN runs r ON r.experiment_id=e.id "
                "WHERE e.library_id=? LIMIT 1",
                (family,),
            ).fetchone()
            active = connection.execute(
                "SELECT r.id FROM experiments e JOIN runs r ON r.experiment_id=e.id "
                "WHERE e.library_id=? AND r.status IN ('queued','running') "
                "ORDER BY r.ordinal LIMIT 1",
                (family,),
            ).fetchone()
            return LibraryExperiment(
                _experiment(row),
                row["catalog_state"],
                head["id"],
                history is not None,
                None if active is None else active["id"],
            )

    def experiment(self, experiment_id: str) -> Experiment:
        with self._connect() as connection:
            return _experiment(
                _required(
                    connection,
                    "SELECT * FROM experiments WHERE id=?",
                    experiment_id,
                    "experiment",
                )
            )

    def experiments(
        self,
        after: int = 0,
        limit: int = 50,
        *,
        archived: bool = False,
        name_filter: str = "",
    ) -> list[Experiment]:
        _validate_limit(limit)
        with self._connect() as connection:
            connection.create_function("casefold", 1, str.casefold, deterministic=True)
            return [
                _experiment(row)
                for row in connection.execute(
                    "SELECT * FROM experiments WHERE catalog_state=? AND ordinal>? "
                    "AND instr(casefold(name), ?) > 0 ORDER BY ordinal LIMIT ?",
                    (
                        "archived" if archived else "active",
                        after,
                        name_filter.casefold(),
                        limit,
                    ),
                )
            ]

    def run_catalog(
        self, before: int = 0, limit: int = 50, *, name_filter: str = ""
    ) -> list[RunCatalogEntry]:
        _validate_limit(limit)
        with self._connect() as connection:
            connection.create_function("casefold", 1, str.casefold, deterministic=True)
            return [
                _run_catalog_entry(row)
                for row in connection.execute(
                    _RUN_CATALOG_SELECT
                    + "WHERE (?=0 OR r.ordinal<?) AND instr(casefold(e.name), ?) > 0 "
                    "ORDER BY r.ordinal DESC LIMIT ?",
                    (before, before, name_filter.casefold(), limit),
                )
            ]

    def run_catalog_entry(self, run_id: str) -> RunCatalogEntry:
        with self._connect() as connection:
            return _run_catalog_entry(
                _required(
                    connection, _RUN_CATALOG_SELECT + "WHERE r.id=?", run_id, "run"
                )
            )

    def library_runs(
        self, experiment_id: str, after: int = 0, limit: int = 50
    ) -> list[LibraryRun]:
        _validate_limit(limit)
        with self._connect() as connection:
            connection.execute("BEGIN")
            experiment = _required(
                connection,
                "SELECT library_id FROM experiments WHERE id=?",
                experiment_id,
                "experiment",
            )
            return [
                LibraryRun(
                    row["ordinal"],
                    row["id"],
                    PolicyKind(row["policy"]),
                    RunStatus(row["status"]),
                    row["created_at"],
                )
                for row in connection.execute(
                    "SELECT r.ordinal,r.id,e.policy,r.status,r.created_at "
                    "FROM experiments e JOIN runs r ON r.experiment_id=e.id "
                    "WHERE e.library_id=? AND r.ordinal>? ORDER BY r.ordinal LIMIT ?",
                    (experiment["library_id"], after, limit),
                )
            ]

    def enqueue(
        self,
        experiment_id: str,
        mode: RunMode,
        *,
        checkpoint_id: str | None = None,
        epsilon: float | None = None,
        provenance: BuildProvenance | None = None,
        policy: PolicyKind | None = None,
        trace: traces.TracePlan | None = None,
    ) -> Run:
        with self._connect(write=True) as db:
            return self._enqueue(
                db,
                experiment_id,
                mode,
                checkpoint_id=checkpoint_id,
                epsilon=epsilon,
                provenance=provenance,
                policy=policy,
                trace=trace,
            )

    def enqueue_pair(
        self,
        experiment_id: str,
        choices: tuple[tuple[PolicyKind, str | None], tuple[PolicyKind, str | None]],
        trace: traces.TracePlan,
    ) -> list[Run]:
        # Roll back both variants on checkpoint or queue failure.
        with self._connect(write=True) as db:
            return [
                self._enqueue(
                    db,
                    experiment_id,
                    RunMode.FROZEN if checkpoint else RunMode.BASELINE,
                    policy=policy,
                    checkpoint_id=checkpoint,
                    trace=trace,
                )
                for policy, checkpoint in choices
            ]

    def _enqueue(
        self,
        connection: sqlite3.Connection,
        experiment_id: str,
        mode: RunMode,
        *,
        checkpoint_id: str | None = None,
        epsilon: float | None = None,
        provenance: BuildProvenance | None = None,
        policy: PolicyKind | None = None,
        trace: traces.TracePlan | None = None,
    ) -> Run:
        _validate_mode(mode, checkpoint_id, epsilon)
        if provenance is None:
            provenance = BuildProvenance.capture()
        raw = _encode(asdict(provenance)).decode()
        experiment = self._active_experiment(connection, experiment_id)
        effective_policy = policy or PolicyKind(experiment["policy"])
        learned = effective_policy is PolicyKind.Q_LEARNING
        if learned == (mode is RunMode.BASELINE):
            raise Conflict("run mode is incompatible with the experiment policy")
        config = _decode(experiment["config"])
        if learned and config["worldRulesetVersion"] != WORLD_RULESET_VERSION:
            raise Conflict(
                f"world ruleset v{config['worldRulesetVersion']} "
                "supports baseline policies"
            )
        interval = config["snapshotEvery"]
        horizon: int = experiment["target_ticks"]
        if type(interval) is not int or interval < 1:
            raise ValueError("stored snapshot interval is invalid")
        if 2 + (horizon - 1) // interval > MAX_RUN_SNAPSHOTS:
            raise SnapshotBudgetExceeded(
                f"The run can produce more than {MAX_RUN_SNAPSHOTS} snapshots. "
                "Increase snapshotEvery in a new experiment."
            )
        if checkpoint_id is not None:
            checkpoint = self._checkpoint_by_id(connection, checkpoint_id)
            try:
                tables = decode_checkpoint(
                    self._checkpoint_bytes(connection, checkpoint)
                )
            except (ValueError, ArtifactUnavailable) as exc:
                raise IncompatibleCheckpoint(
                    "checkpoint artifact is unavailable or incompatible"
                ) from exc
            if tables.plan.agents.population != experiment["population"]:
                raise IncompatibleCheckpoint("checkpoint population is incompatible")
            seeds = tables.plan.seeds
            root = int(experiment["seed"])
            if root in seeds.training or root in seeds.tuning:
                raise IncompatibleCheckpoint(
                    "run seed overlaps checkpoint training or tuning"
                )
            if mode is RunMode.FROZEN and seeds.held_out and root not in seeds.held_out:
                raise IncompatibleCheckpoint(
                    "run seed is outside the declared held-out roots"
                )
            if mode is RunMode.ADAPTATION and root in seeds.held_out:
                raise IncompatibleCheckpoint(
                    "adaptation seed overlaps declared held-out roots"
                )
        count = connection.execute(
            "SELECT COUNT(*) FROM runs WHERE status='queued'"
        ).fetchone()[0]
        if count >= MAX_QUEUED_RUNS:
            raise QueueFull("local run queue is full")
        if effective_policy.value != experiment["policy"]:
            record = _decode(experiment["config"])
            record["policy"] = effective_policy.value
            variant = _encode(record)
            variant_id = uuid4().hex
            connection.execute(
                "INSERT INTO experiments "
                "(id,name,config,config_sha256,created_at,seed,policy,"
                "population,target_ticks,library_id,catalog_state) "
                "SELECT ?,name,?,?,?,seed,?,population,target_ticks,library_id,"
                "'run_variant' "
                "FROM experiments WHERE id=?",
                (
                    variant_id,
                    variant.decode(),
                    sha256(variant).hexdigest(),
                    _now(),
                    effective_policy.value,
                    experiment_id,
                ),
            )
            experiment_id = variant_id
        run_id, timestamp = uuid4().hex, _now()
        connection.execute(
            "INSERT INTO runs (id,experiment_id,seed,mode,checkpoint_id,epsilon,"
            "provenance,target_ticks,status,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,'queued',?,?)",
            (
                run_id,
                experiment_id,
                experiment["seed"],
                mode.value,
                checkpoint_id,
                epsilon,
                raw,
                experiment["target_ticks"],
                timestamp,
                timestamp,
            ),
        )
        if trace is not None:
            if mode is RunMode.ADAPTATION:
                raise Conflict("Adaptive policies do not support decision recording.")
            try:
                trace.validate(experiment["population"], horizon)
            except ValueError as exc:
                raise Conflict(str(exc)) from exc
            traces.register(connection, run_id, trace)
        return self._run_by_id(connection, run_id)

    @contextmanager
    def paired_traces(
        self, left: str, right: str
    ) -> Iterator[Callable[[int], tuple[dict[str, object], dict[str, object]]]]:
        with self._connect() as db:
            db.execute("BEGIN")
            for run_id in (left, right):
                if not self._run_by_id(db, run_id).status.terminal:
                    raise Conflict(
                        "Wait for both runs to finish before comparing decisions."
                    )
            yield lambda tick: (
                traces.read(db, left, tick),
                traces.read(db, right, tick),
            )

    def snapshot_at(self, run_id: str, tick: int) -> dict[str, object] | None:
        with self._connect() as db:
            run = self._run_by_id(db, run_id)
            last = run.last_committed_tick
            row = db.execute(
                "SELECT * FROM artifacts WHERE run_id=? AND tick<=? "
                "ORDER BY tick DESC LIMIT 1",
                (run_id, min(tick, last if last is not None else -1)),
            ).fetchone()
            return self.read_snapshot(_artifact(row)) if row else None

    def trace_plan(self, run_id: str) -> traces.TracePlan | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM decision_traces WHERE run_id=? AND deleted=0",
                (run_id,),
            ).fetchone()
            return traces.plan_from(row) if row else None

    def trace(self, run_id: str, tick: int | None = None) -> dict[str, object]:
        with self._connect() as db:
            db.execute("BEGIN")
            self._run_by_id(db, run_id)
            return traces.read(db, run_id, tick)

    def trace_usage(self) -> dict[str, int]:
        with self._connect() as db:
            total, size = db.execute(
                "SELECT count(*),coalesce(sum(size),0) FROM decision_traces "
                "WHERE deleted=0"
            ).fetchone()
            return {
                "runs": total,
                "bytes": size,
                "storedBytes": db.execute(
                    "SELECT coalesce(sum(length(payload)),0) FROM decision_frames"
                ).fetchone()[0],
                "maxAgents": traces.MAX_AGENTS,
                "maxDecisions": traces.MAX_DECISIONS,
                "maxBytes": traces.MAX_BYTES,
            }

    def delete_trace(self, run_id: str) -> None:
        with self._connect(write=True) as db:
            if not self._run_by_id(db, run_id).status.terminal:
                raise Conflict("Wait for the run to finish before deleting decisions.")
            db.execute("DELETE FROM decision_frames WHERE run_id=?", (run_id,))
            db.execute(
                "UPDATE decision_traces SET deleted=1,plan='{}',plan_checksum='',"
                "size=0,"
                "records=0,last_tick=NULL WHERE run_id=?",
                (run_id,),
            )

    def run(self, run_id: str) -> Run:
        with self._connect() as connection:
            return self._run_by_id(connection, run_id)

    def claim_next(self) -> Run | None:
        with self._connect(write=True) as connection:
            row = connection.execute(
                "SELECT id FROM runs WHERE status='queued' ORDER BY ordinal LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            run_id: str = row["id"]
            connection.execute(
                "UPDATE runs SET status='running',updated_at=? WHERE id=?",
                (_now(), run_id),
            )
            return self._run_by_id(connection, run_id)

    def fail_abandoned(self) -> int:
        with self._connect(write=True) as connection:
            return connection.execute(
                "UPDATE runs SET status='failed',terminal_reason='server_restarted',"
                "updated_at=? WHERE status IN ('queued','running')",
                (_now(),),
            ).rowcount

    def finish_if_active(
        self,
        run_id: str,
        status: Literal[RunStatus.CANCELLED, RunStatus.FAILED],
        reason: str,
    ) -> Run:
        with self._connect(write=True) as connection:
            connection.execute(
                "UPDATE runs SET status=?,terminal_reason=?,updated_at=? "
                "WHERE id=? AND status IN ('queued','running')",
                (status, reason, _now(), run_id),
            )
            return self._run_by_id(connection, run_id)

    def transition(
        self, run_id: str, target: RunStatus, reason: str | None = None
    ) -> Run:
        with self._connect(write=True) as connection:
            run = self._run_by_id(connection, run_id)
            allowed = {
                RunStatus.QUEUED: {
                    RunStatus.RUNNING,
                    RunStatus.FAILED,
                    RunStatus.CANCELLED,
                },
                RunStatus.RUNNING: {
                    RunStatus.COMPLETED,
                    RunStatus.FAILED,
                    RunStatus.CANCELLED,
                },
            }
            if target not in allowed.get(run.status, set()):
                raise Conflict("invalid run status transition")
            if target is RunStatus.RUNNING:
                if reason is not None:
                    raise ValueError("a running task cannot have a terminal reason")
            elif reason is None or not 1 <= len(reason.strip()) <= 120:
                raise ValueError(
                    "terminal runs require a reason of 1 to 120 characters"
                )
            if target is RunStatus.COMPLETED:
                self._validate_completion(connection, run, reason)
            connection.execute(
                "UPDATE runs SET status=?,terminal_reason=?,updated_at=? "
                "WHERE id=? AND status=?",
                (target.value, reason, _now(), run_id, run.status.value),
            )
            return self._run_by_id(connection, run_id)

    @staticmethod
    def _validate_completion(
        connection: sqlite3.Connection, run: Run, reason: str | None
    ) -> None:
        if run.last_committed_tick is None:
            raise Conflict("a completed run needs committed terminal measurements")
        row = connection.execute(
            "SELECT metrics FROM metric_samples WHERE run_id=? AND tick=?",
            (run.id, run.last_committed_tick),
        ).fetchone()
        survival = _decode(row["metrics"]).get("survival") if row is not None else None
        living = survival.get("numerator") if isinstance(survival, dict) else None
        if reason == StopReason.EXTINCTION and living == 0:
            return
        if (
            reason == StopReason.TIME_LIMIT
            and run.last_committed_tick == run.target_ticks - 1
            and type(living) is int
            and living > 0
        ):
            return
        raise Conflict(
            "terminal reason is incompatible with the committed measurements"
        )

    def commit_initial(self, run_id: str, snapshot: Snapshot) -> None:
        with self._connect(write=True) as connection:
            run = self._run_by_id(connection, run_id)
            if (
                run.status is not RunStatus.RUNNING
                or run.last_committed_tick is not None
            ):
                raise Conflict("initial snapshot must precede the first committed tick")
            if connection.execute(
                "SELECT 1 FROM artifacts WHERE run_id=? AND tick=-1", (run_id,)
            ).fetchone():
                raise Conflict("an initial snapshot is already committed")
            self._store_snapshot(connection, run, -1, snapshot)

    def commit_sample(
        self,
        run_id: str,
        sample: Sample,
        *,
        stop_reason: StopReason | None = None,
        trace: traces.Frame | None = None,
    ) -> Run:
        tick = sample.metrics.tick
        if (
            type(tick) is not int
            or sample.metrics.schema_version != METRIC_SCHEMA_VERSION
        ):
            raise ValueError("invalid metric tick or schema version")
        raw = _encode(asdict(sample.metrics)).decode()
        with self._connect(write=True) as connection:
            run = self._run_by_id(connection, run_id)
            previous = run.last_committed_tick
            expected = 0 if previous is None else previous + 1
            if (
                run.status is not RunStatus.RUNNING
                or tick != expected
                or tick >= run.target_ticks
            ):
                raise Conflict("run needs the next contiguous committed tick")
            if sample.metrics.survival.denominator != run.population:
                raise ValueError("metric cohort does not match the run population")
            if isinstance(sample.metrics, RegrowthTickMetrics) != (
                run.world.ruleset != WORLD_RULESET_VERSION
            ):
                raise ValueError("regrowth measurements must match the world ruleset")
            if trace is not None:
                traces.store(connection, run_id, tick, trace)
            if sample.snapshot is not None:
                self._store_snapshot(
                    connection, run, tick, sample.snapshot, sample.agent_actions
                )
            connection.execute(
                "INSERT INTO metric_samples VALUES (?,?,?)", (run_id, tick, raw)
            )
            connection.execute(
                "UPDATE runs SET last_committed_tick=?,updated_at=? WHERE id=?",
                (tick, _now(), run_id),
            )
            run = self._run_by_id(connection, run_id)
            if stop_reason is not None:
                self._validate_completion(connection, run, stop_reason)
                connection.execute(
                    "UPDATE runs SET status='completed',terminal_reason=? WHERE id=?",
                    (stop_reason, run_id),
                )
                return self._run_by_id(connection, run_id)
            return run

    @staticmethod
    def _run_by_id(connection: sqlite3.Connection, run_id: str) -> Run:
        row = _required(
            connection,
            "SELECT r.*, e.config_sha256, e.population, "
            "json_extract(e.config, '$.width') AS width, "
            "json_extract(e.config, '$.height') AS height, "
            "json_extract(e.config, '$.worldRulesetVersion') AS world_ruleset, "
            "json_extract(e.config, '$.seasonalRegrowth') AS seasonal, "
            "json_extract(e.config, '$.movementEnergyCost') AS movement_cost "
            "FROM runs r "
            "JOIN experiments e ON e.id=r.experiment_id WHERE r.id=?",
            run_id,
            "run",
        )
        return Run(
            row["id"],
            row["experiment_id"],
            row["config_sha256"],
            row["seed"],
            RunMode(row["mode"]),
            row["checkpoint_id"],
            row["epsilon"],
            _decode(row["provenance"]),
            row["target_ticks"],
            RunStatus(row["status"]),
            row["last_committed_tick"],
            row["terminal_reason"],
            row["created_at"],
            row["updated_at"],
            WorldConfig(
                row["width"],
                row["height"],
                int(row["seed"]),
                ruleset=row["world_ruleset"],
                seasonal_regrowth=bool(row["seasonal"]),
                **(
                    {"movement_energy_cost": row["movement_cost"]}
                    if row["movement_cost"] is not None
                    else {}
                ),
            ),
            row["population"],
        )

    def _store_snapshot(
        self,
        connection: sqlite3.Connection,
        run: Run,
        tick: int,
        snapshot: Snapshot,
        agent_actions: tuple[AgentActionSample, ...] | None = None,
    ) -> None:
        if (
            snapshot.tick != tick + 1
            or snapshot.market is None
            or snapshot.world.config != run.world
            or len(snapshot.agents) != run.population
        ):
            raise ValueError("snapshot does not match the committed tick or scenario")
        count = connection.execute(
            "SELECT COUNT(*) FROM artifacts WHERE run_id=?", (run.id,)
        ).fetchone()[0]
        if count >= MAX_RUN_SNAPSHOTS:
            raise SnapshotBudgetExceeded("The run reached its stored snapshot limit.")
        record: dict[str, object] = {
            "schemaVersion": 1,
            "tick": None if tick == -1 else tick,
            "completedTicks": snapshot.tick,
            "state": state_record(snapshot),
        }
        if agent_actions is not None:
            record["agentActions"] = [
                {"agentId": item.agent_id, "action": item.action, "reward": item.reward}
                for item in agent_actions
            ]
        raw = _encode(record, MAX_SNAPSHOT_BYTES)
        ref = self.artifacts.publish(ArtifactKind.SNAPSHOT, raw)
        _insert_artifact(connection, ref, run.id, tick)

    def metrics(
        self,
        run_id: str,
        after: int = -1,
        limit: int = 50,
        *,
        through: int | None = None,
    ) -> list[tuple[int, dict[str, object]]]:
        _validate_limit(limit)
        with self._connect() as connection:
            run = self._run_by_id(connection, run_id)
            return [
                (row["tick"], _decode(row["metrics"]))
                for row in connection.execute(
                    "SELECT tick,metrics FROM metric_samples "
                    "WHERE run_id=? AND tick>? AND tick<=? ORDER BY tick LIMIT ?",
                    (
                        run_id,
                        after,
                        run.target_ticks - 1 if through is None else through,
                        limit,
                    ),
                )
            ]

    def result_state(self, run_id: str) -> tuple[Run, int]:
        with self._connect() as connection:
            # Initial snapshot publication can change coverage without advancing a tick.
            connection.execute("BEGIN")
            run = self._run_by_id(connection, run_id)
            row = connection.execute(
                "SELECT COUNT(*) FROM artifacts WHERE run_id=? AND kind='snapshot'",
                (run_id,),
            ).fetchone()
            return run, int(row[0])

    def metrics_at(
        self, run_id: str, ticks: list[int]
    ) -> Iterator[tuple[int, dict[str, object], int]]:
        if not ticks:
            return
        _validate_limit(len(ticks))
        slots = ",".join("?" for _ in ticks)
        with self._connect() as connection:
            for row in connection.execute(
                "SELECT tick,metrics,length(CAST(metrics AS BLOB)) AS bytes "
                f"FROM metric_samples WHERE run_id=? AND tick IN ({slots}) "
                "ORDER BY tick",
                (run_id, *ticks),
            ):
                yield row["tick"], _decode(row["metrics"]), row["bytes"]

    def snapshots(
        self, run_id: str, after: int = -2, limit: int = 50
    ) -> list[tuple[int, Artifact]]:
        _validate_limit(limit)
        with self._connect() as connection:
            self._run_by_id(connection, run_id)
            return [
                (row["tick"], _artifact(row))
                for row in connection.execute(
                    "SELECT * FROM artifacts WHERE run_id=? AND tick>? "
                    "ORDER BY tick LIMIT ?",
                    (run_id, after, limit),
                )
            ]

    def read_snapshot(self, artifact: Artifact) -> dict[str, object]:
        if artifact.kind is not ArtifactKind.SNAPSHOT:
            raise ValueError("artifact is not a snapshot")
        return _decode(self.artifacts.read(artifact))

    def latest_snapshot(self, run: Run, after: int) -> tuple[int, Artifact] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM artifacts WHERE run_id=? AND tick>? AND tick<=? "
                "ORDER BY tick DESC LIMIT 1",
                (
                    run.id,
                    after,
                    -1 if run.last_committed_tick is None else run.last_committed_tick,
                ),
            ).fetchone()
            return None if row is None else (row["tick"], _artifact(row))

    def import_checkpoint(self, source: Path) -> Checkpoint:
        if not stat.S_ISREG(source.stat().st_mode):
            raise ValueError("checkpoint source must be a regular file")
        with source.open("rb") as stream:
            raw = stream.read(MAX_CHECKPOINT_BYTES + 1)
        data = decode_checkpoint(raw)
        versions = {
            "schema": CHECKPOINT_SCHEMA_VERSION,
            "worldRuleset": WORLD_RULESET_VERSION,
            "rng": RNG_VERSION,
            "algorithm": Q_LEARNING_VERSION,
            "encoding": Q_ENCODING_VERSION,
            "reward": REWARD_VERSION,
        }
        with self._connect(write=True) as connection:
            ref = self.artifacts.publish(ArtifactKind.CHECKPOINT, raw)
            _insert_artifact(connection, ref)
            checkpoint_id = uuid4().hex
            connection.execute(
                "INSERT INTO checkpoints (id,artifact_id,population,versions,"
                "provenance,completed_episodes,table_sha256,created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    checkpoint_id,
                    ref.id,
                    data.plan.agents.population,
                    canonical_json(versions),
                    _encode(asdict(data.provenance), MAX_CHECKPOINT_BYTES).decode(),
                    len(data.plan.seeds.training),
                    data.table_sha256,
                    _now(),
                ),
            )
            return self._checkpoint_by_id(connection, checkpoint_id)

    def checkpoints(self, after: int = 0, limit: int = 50) -> list[CheckpointSummary]:
        _validate_limit(limit)
        with self._connect() as connection:
            return [
                CheckpointSummary(
                    row["ordinal"],
                    row["id"],
                    row["population"],
                    _decode(row["versions"]),
                    row["completed_episodes"],
                    row["table_sha256"],
                    row["created_at"],
                )
                for row in connection.execute(
                    "SELECT ordinal,id,population,versions,completed_episodes,"
                    "table_sha256,created_at FROM checkpoints WHERE ordinal>? "
                    "ORDER BY ordinal LIMIT ?",
                    (after, limit),
                )
            ]

    def checkpoint(self, checkpoint_id: str) -> Checkpoint:
        with self._connect() as connection:
            return self._checkpoint_by_id(connection, checkpoint_id)

    def checkpoint_bytes(self, checkpoint_id: str) -> bytes:
        with self._connect() as connection:
            checkpoint = self._checkpoint_by_id(connection, checkpoint_id)
            return self._checkpoint_bytes(connection, checkpoint)

    def _checkpoint_bytes(
        self, connection: sqlite3.Connection, checkpoint: Checkpoint
    ) -> bytes:
        artifact = _artifact(
            _required(
                connection,
                "SELECT * FROM artifacts WHERE id=?",
                checkpoint.artifact_id,
                "artifact",
            )
        )
        return self.artifacts.read(artifact)

    @staticmethod
    def _checkpoint_by_id(
        connection: sqlite3.Connection, checkpoint_id: str
    ) -> Checkpoint:
        return _checkpoint(
            _required(
                connection,
                "SELECT * FROM checkpoints WHERE id=?",
                checkpoint_id,
                "checkpoint",
            )
        )

    def reconcile(self) -> list[ReconciliationIssue]:
        with self._connect(write=True) as connection:
            return reconcile_artifacts(connection, self.artifacts)


def reconcile_artifacts(
    connection: sqlite3.Connection, artifacts: ArtifactStore
) -> list[ReconciliationIssue]:
    refs = [
        _artifact(row)
        for row in connection.execute("SELECT * FROM artifacts ORDER BY relative_key")
    ]
    issues = [
        ReconciliationIssue(f"trace/{i}", "corrupt") for i in traces.audit(connection)
    ]
    for ref in refs:
        try:
            artifacts.read(ref)
        except ArtifactUnavailable as exc:
            issues.append(ReconciliationIssue(ref.key, exc.reason))
    issues.extend(
        ReconciliationIssue(key, "orphan")
        for key in sorted(artifacts.keys() - {ref.key for ref in refs})
    )
    return issues


def _required(
    connection: sqlite3.Connection, query: str, id_value: str, label: str
) -> sqlite3.Row:
    row: sqlite3.Row | None = connection.execute(query, (id_value,)).fetchone()
    if row is None:
        raise NotFound(f"{label} not found")
    return row


def _experiment(row: sqlite3.Row) -> Experiment:
    return Experiment(
        row["ordinal"],
        row["id"],
        row["name"],
        _decode(row["config"]),
        row["config_sha256"],
        row["created_at"],
    )


def _artifact(row: sqlite3.Row) -> Artifact:
    return Artifact(
        row["id"],
        ArtifactKind(row["kind"]),
        row["relative_key"],
        row["size"],
        row["sha256"],
        row["version"],
    )


def _checkpoint(row: sqlite3.Row) -> Checkpoint:
    return Checkpoint(
        row["ordinal"],
        row["id"],
        row["population"],
        _decode(row["versions"]),
        row["completed_episodes"],
        row["table_sha256"],
        row["created_at"],
        row["artifact_id"],
        _decode(row["provenance"]),
    )


def _insert_artifact(
    connection: sqlite3.Connection,
    ref: Artifact,
    run_id: str | None = None,
    tick: int | None = None,
) -> None:
    connection.execute(
        "INSERT INTO artifacts VALUES (?,?,?,?,?,?,?,?,?)",
        (
            ref.id,
            ref.kind.value,
            ref.key,
            ref.size,
            ref.sha256,
            ref.version,
            run_id,
            tick,
            _now(),
        ),
    )


def _validate_mode(
    mode: RunMode, checkpoint_id: str | None, epsilon: float | None
) -> None:
    if not isinstance(mode, RunMode) or (mode is RunMode.BASELINE) != (
        checkpoint_id is None
    ):
        raise ValueError("checkpoint is required for Q-learning modes only")
    if mode is RunMode.ADAPTATION:
        if (
            epsilon is None
            or type(epsilon) not in (int, float)
            or not 0 <= epsilon <= 1
        ):
            raise ValueError("adaptation requires epsilon between 0 and 1")
    elif epsilon is not None:
        raise ValueError("epsilon is only configurable for adaptation")


def _validate_limit(limit: int) -> None:
    if type(limit) is not int or not 1 <= limit <= MAX_PAGE_ROWS:
        raise ValueError("invalid repository page limit")


def _encode(record: dict[str, object], limit: int = MAX_RECORD_BYTES) -> bytes:
    raw = json.dumps(
        record,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    if len(raw) > limit:
        raise ValueError("record exceeds its byte limit")
    return raw


def _decode(raw: str | bytes) -> dict[str, object]:
    record: object = json.loads(raw)
    if not isinstance(record, dict):
        raise ValueError("invalid stored JSON object")
    return record


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")
