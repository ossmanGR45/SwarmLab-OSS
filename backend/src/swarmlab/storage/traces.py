"""DecisionTrace v1. The repository owns the surrounding tick transaction."""

import json
import sqlite3
import zlib
from dataclasses import asdict, dataclass
from hashlib import sha256

from .artifacts import ArtifactUnavailable

MAX_AGENTS = 50
MAX_DECISIONS = 10_000
MAX_BYTES = 16 * 1024 * 1024
MAX_FRAME = 128 * 1024


@dataclass(frozen=True, slots=True)
class TracePlan:
    agents: tuple[int, ...]
    start: int
    end: int
    stride: int

    def validate(self, population: int, horizon: int) -> None:
        if (
            not 1 <= len(self.agents) <= MAX_AGENTS
            or len(set(self.agents)) != len(self.agents)
            or any(type(i) is not int or not 0 <= i < population for i in self.agents)
        ):
            raise ValueError("Choose 1 to 50 distinct agents from this run.")
        if (
            any(type(i) is not int for i in (self.start, self.end, self.stride))
            or not 0 <= self.start <= self.end < horizon
            or not 1 <= self.stride <= 10_000
        ):
            raise ValueError("Select a valid inclusive tick range and positive stride.")
        if (
            len(self.agents) * (1 + (self.end - self.start) // self.stride)
            > MAX_DECISIONS
        ):
            raise ValueError(
                "Recording exceeds 10,000 decisions. Reduce agents or ticks."
            )

    def includes(self, tick: int) -> bool:
        return self.start <= tick <= self.end and (tick - self.start) % self.stride == 0


@dataclass(frozen=True, slots=True)
class Frame:
    """The worker sends one encoded batch or a single overflow marker."""

    payload: bytes
    agents: tuple[int, ...]
    size: int

    @classmethod
    def encode(cls, raw: bytes, agents: tuple[int, ...], remaining: int) -> Frame:
        if len(raw) > min(MAX_FRAME, remaining):
            return cls(b"", (), 0)
        packed = zlib.compress(raw, level=1)
        if len(packed) >= len(raw):
            return cls(raw, agents, len(raw))
        return cls(packed, agents, len(raw))


def unpack(raw: bytes, size: int) -> bytes:
    if not 0 < size <= MAX_FRAME or len(raw) > size:
        raise ArtifactUnavailable("corrupt")
    if len(raw) == size:
        return raw
    decoder = zlib.decompressobj()
    try:
        result = decoder.decompress(raw, size + 1)
    except zlib.error as error:
        raise ArtifactUnavailable("corrupt") from error
    if not decoder.eof or decoder.unused_data or len(result) != size:
        raise ArtifactUnavailable("corrupt")
    return result


def plan_from(meta: sqlite3.Row) -> TracePlan:
    raw = meta["plan"]
    if (
        not isinstance(raw, str)
        or len(raw) > 1024
        or digest(meta["run_id"], -1, raw.encode()) != meta["plan_checksum"]
    ):
        raise ArtifactUnavailable("corrupt")
    try:
        data = json.loads(raw)
        plan = TracePlan(
            tuple(data["agents"]), data["start"], data["end"], data["stride"]
        )
        plan.validate(500, 10000)
        last = meta["last_tick"]
        if last is not None and (type(last) is not int or not plan.includes(last)):
            raise ValueError("unexpected trace progress")
        return plan
    except (ValueError, KeyError, TypeError) as error:
        raise ArtifactUnavailable("corrupt") from error


def register(db: sqlite3.Connection, run_id: str, plan: TracePlan) -> None:
    raw = json.dumps(asdict(plan))
    db.execute(
        "INSERT INTO decision_traces(run_id,plan,plan_checksum) VALUES (?,?,?)",
        (run_id, raw, digest(run_id, -1, raw.encode())),
    )


def digest(run_id: str, tick: int, raw: bytes, size: int | None = None) -> str:
    return sha256(f"v1/{run_id}/{tick}/{size}/".encode() + raw).hexdigest()


def store(db: sqlite3.Connection, run_id: str, tick: int, batch: Frame) -> None:
    raw = batch.payload
    meta = db.execute(
        "SELECT * FROM decision_traces WHERE run_id=?", (run_id,)
    ).fetchone()
    if not meta or meta["deleted"]:
        raise ValueError("trace not requested")
    if meta["limited"]:
        return
    plan = plan_from(meta)
    previous = meta["last_tick"]
    expected = plan.start if previous is None else previous + plan.stride
    if tick != expected or not plan.includes(tick):
        raise ValueError("unexpected trace tick")
    if (
        not raw
        or not len(raw) <= batch.size <= MAX_FRAME
        or meta["size"] + batch.size > MAX_BYTES
    ):
        db.execute("UPDATE decision_traces SET limited=1 WHERE run_id=?", (run_id,))
        return
    count = len(batch.agents)
    if (
        count != len(set(batch.agents))
        or not set(batch.agents).issubset(plan.agents)
        or meta["records"] + count > MAX_DECISIONS
    ):
        raise ValueError("unexpected trace agents")
    db.execute(
        "INSERT INTO decision_frames VALUES (?,?,?,?,?,?)",
        (run_id, tick, raw, digest(run_id, tick, raw, batch.size), count, batch.size),
    )
    db.execute(
        "UPDATE decision_traces SET records=records+?,size=size+?,"
        "last_tick=? WHERE run_id=?",
        (count, batch.size, tick, run_id),
    )


def read(db: sqlite3.Connection, run_id: str, tick: int | None) -> dict[str, object]:
    meta = db.execute(
        "SELECT * FROM decision_traces WHERE run_id=?", (run_id,)
    ).fetchone()
    if not meta or meta["deleted"]:
        return {"schemaVersion": 1, "state": "deleted" if meta else "unavailable"}
    plan = plan_from(meta)
    last = meta["last_tick"]
    data: dict[str, object] = {
        "schemaVersion": 1,
        "state": "limited" if meta["limited"] else "recorded",
        "plan": asdict(plan),
        "records": meta["records"],
        "bytes": meta["size"],
        "lastTick": last,
    }
    if tick is None:
        tick = last
    if tick is not None and last is not None and tick <= last and plan.includes(tick):
        row = db.execute(
            "SELECT payload,checksum,size FROM decision_frames "
            "WHERE run_id=? AND tick=?",
            (run_id, tick),
        ).fetchone()
        if (
            not row
            or not isinstance(row["payload"], bytes)
            or digest(run_id, tick, row["payload"], row["size"]) != row["checksum"]
        ):
            raise ArtifactUnavailable("corrupt")
        data.update(
            tick=tick, decisions=json.loads(unpack(row["payload"], row["size"]))
        )
    return data


def audit(db: sqlite3.Connection) -> list[str]:
    if db.execute("PRAGMA user_version").fetchone()[0] < 3:
        return []
    issues = []
    for meta in db.execute("SELECT * FROM decision_traces WHERE deleted=0"):
        run_id = meta["run_id"]
        size = count = 0
        last = None
        try:
            plan = plan_from(meta)
        except ArtifactUnavailable:
            issues.append(run_id)
            continue
        for row in db.execute(
            "SELECT * FROM decision_frames WHERE run_id=? ORDER BY tick", (run_id,)
        ):
            expected = plan.start if last is None else last + plan.stride
            raw = row["payload"]
            last = row["tick"]
            if (
                not isinstance(raw, bytes)
                or last != expected
                or digest(run_id, last, raw, row["size"]) != row["checksum"]
            ):
                issues.append(run_id)
                break
            try:
                size += len(unpack(raw, row["size"]))
            except ArtifactUnavailable:
                issues.append(run_id)
                break
            count += row["records"]
        else:
            if (size, count, last) != (
                meta["size"],
                meta["records"],
                meta["last_tick"],
            ):
                issues.append(run_id)
    return issues
