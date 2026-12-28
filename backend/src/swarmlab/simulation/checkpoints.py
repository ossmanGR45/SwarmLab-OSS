"""Bounded v1 and v2 interchange for training plans and independent Q-tables."""

import json
import os
import platform
from base64 import b64decode, b64encode
from dataclasses import asdict, dataclass, field
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from .agents import Action, AgentConfig
from .q_learning import (
    Q_ENCODING_VERSION,
    Q_LEARNING_VERSION,
    Q_TABLE_BYTES,
    Q_TABLE_SHAPE,
    QLearningConfig,
    decode_table_bytes,
)
from .randomness import MAX_ROOT_SEED, RNG_VERSION
from .rewards import REWARD_VERSION
from .world import WORLD_RULESET_VERSION, WorldConfig

# Legacy import for v1 callers. Use plan.checkpoint_schema for individual files.
CHECKPOINT_SCHEMA_VERSION = 1
MAX_V1_EPISODES = 50
MAX_TRAINING_EPISODES = 1_000
MAX_CHECKPOINT_BYTES = 8 * 1024 * 1024
MAX_TRAINING_AGENT_TICKS = 5_000_000
_VERSIONS = {
    "world_ruleset": WORLD_RULESET_VERSION,
    "rng": RNG_VERSION,
    "algorithm": Q_LEARNING_VERSION,
    "encoding": Q_ENCODING_VERSION,
    "reward": REWARD_VERSION,
}
_ACTION_IDS = [action.value for action in Action]
_DTYPE = "<f4"


@dataclass(frozen=True, slots=True)
class SeedManifest:
    training: tuple[int, ...] = tuple(range(20))
    tuning: tuple[int, ...] = ()
    held_out: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        groups = (self.training, self.tuning, self.held_out)
        if any(type(group) is not tuple for group in groups):
            raise ValueError("seed groups must be tuples")
        if not 1 <= len(self.training) <= MAX_TRAINING_EPISODES:
            raise ValueError(
                f"training requires 1 to {MAX_TRAINING_EPISODES} episode seeds"
            )
        seen: set[int] = set()
        for group in groups:
            for root in group:
                if type(root) is not int or not 0 <= root <= MAX_ROOT_SEED:
                    raise ValueError("episode seed must be an unsigned 64-bit integer")
                if root in seen:
                    raise ValueError(
                        "training, tuning and held-out seeds must be unique"
                    )
                seen.add(root)


@dataclass(frozen=True, slots=True)
class TrainingPlan:
    width: int = 20
    height: int = 20
    agents: AgentConfig = AgentConfig()
    seeds: SeedManifest = SeedManifest()
    learning: QLearningConfig = QLearningConfig()
    epsilon_end: float = 0.05

    def __post_init__(self) -> None:
        WorldConfig(width=self.width, height=self.height)
        QLearningConfig(epsilon=self.epsilon_end)
        planned_ticks = (
            len(self.seeds.training) * self.agents.population * self.agents.duration
        )
        if planned_ticks > MAX_TRAINING_AGENT_TICKS:
            raise ValueError("training exceeds the 5,000,000 planned agent-tick limit")

    @property
    def checkpoint_schema(self) -> int:
        """Keep short schedules readable by the original v1 loader."""
        return (
            CHECKPOINT_SCHEMA_VERSION
            if len(self.seeds.training) <= MAX_V1_EPISODES
            else 2
        )

    def epsilon_schedule(self) -> tuple[float, ...]:
        start = float(self.learning.epsilon)
        end = float(self.epsilon_end)
        intervals = len(self.seeds.training) - 1
        if intervals == 0:
            return (start,)
        return (
            start,
            *(
                start + (end - start) * (index / intervals)
                for index in range(1, intervals)
            ),
            end,
        )


@dataclass(frozen=True, slots=True)
class BuildProvenance:
    swarmlab: str
    python: str
    platform: str
    machine: str
    processor: str
    source_revision: str | None = None
    dependency_lock_sha256: str | None = None

    def __post_init__(self) -> None:
        for label in (
            self.swarmlab,
            self.python,
            self.platform,
            self.machine,
            self.processor,
        ):
            if type(label) is not str or not label:
                raise ValueError(
                    "checkpoint runtime provenance fields must be nonempty text"
                )
        revision = self.source_revision
        if revision is not None and (type(revision) is not str or not revision):
            raise ValueError("invalid source revision")
        digest = self.dependency_lock_sha256
        if digest is not None and (
            type(digest) is not str
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
        ):
            raise ValueError("invalid dependency lock digest")

    @classmethod
    def capture(
        cls,
        *,
        source_revision: str | None = None,
        dependency_lock_sha256: str | None = None,
    ) -> BuildProvenance:
        return cls(
            version("swarmlab"),
            platform.python_version(),
            platform.platform(),
            platform.machine() or "unknown",
            platform.processor() or "unknown",
            source_revision,
            dependency_lock_sha256,
        )


@dataclass(frozen=True, slots=True)
class TrainingCheckpoint:
    plan: TrainingPlan
    provenance: BuildProvenance
    table_bytes: bytes = field(repr=False)
    table_sha256: str = field(init=False)

    def __post_init__(self) -> None:
        decode_table_bytes(self.table_bytes, self.plan.agents.population)
        object.__setattr__(self, "table_sha256", sha256(self.table_bytes).hexdigest())


def save_checkpoint(path: Path, checkpoint: TrainingCheckpoint) -> None:
    """Publish a complete checkpoint atomically in an existing directory."""
    plan = checkpoint.plan
    document = {
        "schema_version": plan.checkpoint_schema,
        "versions": _VERSIONS,
        "action_ids": _ACTION_IDS,
        "scenario": {
            "width": plan.width,
            "height": plan.height,
            "agents": asdict(plan.agents),
        },
        "learning": asdict(plan.learning),
        "epsilon_end": plan.epsilon_end,
        "epsilon_schedule": plan.epsilon_schedule(),
        "completed_episodes": len(plan.seeds.training),
        "seeds": {
            name: [str(seed) for seed in roots]
            for name, roots in asdict(plan.seeds).items()
        },
        "provenance": asdict(checkpoint.provenance),
        "tables": {
            "dtype": _DTYPE,
            "shape": (plan.agents.population, *Q_TABLE_SHAPE),
            "sha256": checkpoint.table_sha256,
            "base64": b64encode(checkpoint.table_bytes).decode("ascii"),
        },
    }
    encoder = json.JSONEncoder(allow_nan=False, sort_keys=True, separators=(",", ":"))
    temporary: Path | None = None
    try:
        with NamedTemporaryFile(
            dir=path.parent, prefix=".swarmlab-", delete=False
        ) as stream:
            temporary = Path(stream.name)
            size = 0
            for chunk in encoder.iterencode(document):
                raw = chunk.encode("utf-8")
                size += len(raw)
                if size > MAX_CHECKPOINT_BYTES:
                    raise ValueError("checkpoint exceeds the 8 MiB limit")
                stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def load_checkpoint(path: Path) -> TrainingCheckpoint:
    """Read and validate a completed schedule before returning any learned state."""
    with path.open("rb") as stream:
        raw = stream.read(MAX_CHECKPOINT_BYTES + 1)
    return decode_checkpoint(raw)


def decode_checkpoint(raw: bytes) -> TrainingCheckpoint:
    """Validate the exact checkpoint bytes read by a caller or artifact store."""
    if len(raw) > MAX_CHECKPOINT_BYTES:
        raise ValueError("checkpoint exceeds the 8 MiB limit")
    try:
        decoded: object = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_unique_keys
        )
    except (ValueError, RecursionError) as exc:
        raise ValueError("invalid checkpoint JSON") from exc
    document = _record(
        decoded,
        "schema_version versions action_ids scenario learning epsilon_end "
        "epsilon_schedule completed_episodes seeds provenance tables",
    )
    versions = _record(document["versions"], " ".join(_VERSIONS))
    for name, version_id in _VERSIONS.items():
        _check_version(versions[name], version_id, name)
    if document["action_ids"] != _ACTION_IDS:
        raise ValueError("incompatible checkpoint action order")

    plan = _load_plan(document)
    _check_version(document["schema_version"], plan.checkpoint_schema, "schema")
    provenance = BuildProvenance(
        **_record(
            document["provenance"],
            "swarmlab python platform machine processor source_revision "
            "dependency_lock_sha256",
        )
    )
    tables = _record(document["tables"], "dtype shape sha256 base64")
    shape = tables["shape"]
    if (
        tables["dtype"] != _DTYPE
        or not isinstance(shape, list)
        or any(type(value) is not int for value in shape)
        or shape != [plan.agents.population, *Q_TABLE_SHAPE]
    ):
        raise ValueError("incompatible checkpoint Q-table dtype or shape")
    payload = _load_payload(tables["base64"], plan.agents.population)
    if tables["sha256"] != sha256(payload).hexdigest():
        raise ValueError("checkpoint Q payload hash mismatch")
    return TrainingCheckpoint(plan, provenance, payload)


def _load_plan(document: dict[str, Any]) -> TrainingPlan:
    scenario = _record(document["scenario"], "width height agents")
    agents = AgentConfig(
        **_record(
            scenario["agents"],
            "population duration energy_cap initial_energy initial_money",
        )
    )
    learning = QLearningConfig(**_record(document["learning"], "alpha gamma epsilon"))
    seeds = _record(document["seeds"], "training tuning held_out")
    plan = TrainingPlan(
        scenario["width"],
        scenario["height"],
        agents,
        SeedManifest(
            *(_load_seeds(seeds[key]) for key in ("training", "tuning", "held_out"))
        ),
        learning,
        document["epsilon_end"],
    )
    completed = document["completed_episodes"]
    if type(completed) is not int or completed != len(plan.seeds.training):
        raise ValueError("checkpoint must contain a completed training schedule")
    schedule = document["epsilon_schedule"]
    if (
        not isinstance(schedule, list)
        or any(type(epsilon) not in (int, float) for epsilon in schedule)
        or tuple(schedule) != plan.epsilon_schedule()
    ):
        raise ValueError("incompatible checkpoint epsilon schedule")
    return plan


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate checkpoint field")
        result[key] = value
    return result


def _record(value: object, fields: str) -> dict[str, Any]:
    if not isinstance(value, dict) or value.keys() != set(fields.split()):
        raise ValueError(f"invalid checkpoint fields, expected {fields}")
    return value


def _check_version(value: object, expected: int, name: str) -> None:
    if type(value) is not int or value != expected:
        raise ValueError(f"incompatible checkpoint {name} version")


def _load_seeds(value: object) -> tuple[int, ...]:
    if not isinstance(value, list):
        raise ValueError("expected a checkpoint seed list")
    roots = []
    for seed in value:
        if (
            type(seed) is not str
            or not 1 <= len(seed) <= 20
            or not seed.isascii()
            or not seed.isdecimal()
            or (len(seed) > 1 and seed[0] == "0")
            or int(seed) > MAX_ROOT_SEED
        ):
            raise ValueError(
                "checkpoint seed must be canonical unsigned 64-bit decimal text"
            )
        roots.append(int(seed))
    return tuple(roots)


def _load_payload(encoded: object, population: int) -> bytes:
    decoded_size = population * Q_TABLE_BYTES
    encoded_size = 4 * ((decoded_size + 2) // 3)
    if (
        type(encoded) is not str
        or len(encoded) != encoded_size
        or not encoded.isascii()
    ):
        raise ValueError("invalid checkpoint Q payload base64 length or encoding")
    payload = b64decode(encoded, validate=True)
    if len(payload) != decoded_size or b64encode(payload).decode("ascii") != encoded:
        raise ValueError("invalid checkpoint Q payload length or encoding")
    return payload
