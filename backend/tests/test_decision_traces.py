"""Exercise the same episode and persistence path as the spawned worker."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from swarmlab.api.decisions import Pair, compare_decisions, decode, difference
from swarmlab.api.models import ConfigInput, StartRun
from swarmlab.api.runner import _execute_episode
from swarmlab.experiment import RunMode
from swarmlab.simulation.agents import Action
from swarmlab.simulation.scheduler import Snapshot
from swarmlab.storage import traces
from swarmlab.storage.artifacts import ArtifactUnavailable
from swarmlab.storage.maintenance import copy_store
from swarmlab.storage.repository import Conflict, Repository, RunStatus
from swarmlab.storage.traces import TracePlan

STUDY = Path(__file__).resolve().parents[2] / "research/evaluation-v1/checkpoint.json"
PLAN = TracePlan((6, 8), 1, 99, 2)


class Sink:
    def __init__(self, repo, run, stop=None):
        self.repo = repo
        self.id = run.id
        self.stop = stop
        self.ticks = []

    def send(self, item):
        if isinstance(item, Snapshot):
            self.repo.commit_initial(self.id, item)
            return
        sample, reason, payload = item
        self.repo.commit_sample(self.id, sample, stop_reason=reason, trace=payload)
        self.ticks.append(sample)

    def recv_bytes(self):
        return b"stop" if len(self.ticks) == self.stop else b""


def play(repo, policy="heuristic", trace=PLAN, stop=None, interval=1, energy=100):
    frozen = policy == "q_learning"
    config = ConfigInput(
        seed="11557885522336586308" if frozen else "42",
        policy=policy,
        width=10 if frozen else 12,
        height=11 if frozen else 12,
        population=10,
        duration=100,
        snapshotEvery=interval,
        initialEnergy=energy,
    ).domain()
    exp = repo.create_experiment("Trace", config)
    mode = RunMode.FROZEN if frozen else RunMode.BASELINE
    checkpoint = repo.import_checkpoint(STUDY).id if frozen else None
    run = repo.enqueue(exp.id, mode, trace=trace, checkpoint_id=checkpoint)
    assert repo.claim_next().id == run.id
    sink = Sink(repo, run, stop)
    _execute_episode(
        sink,
        config,
        mode,
        None,
        repo.checkpoint_bytes(checkpoint) if frozen else None,
        repo.trace_plan(run.id),
    )
    return sink


@pytest.mark.parametrize("policy", ["heuristic", "random", "q_learning"])
def test_decisions_do_not_change_state_actions_or_rewards(tmp_path, policy):
    repo = Repository(tmp_path)
    plain = play(repo, policy, None)
    recorded = play(repo, policy)
    assert plain.ticks == recorded.ticks
    assert repo.trace(plain.id)["state"] == "unavailable"
    assert "decisions" not in repo.trace(recorded.id, 2)
    for tick in range(1, len(plain.ticks), 2):
        sample = plain.ticks[tick]
        page = repo.trace(recorded.id, tick)
        assert page["tick"] == tick
        assert str(tmp_path) not in json.dumps(page)
        for key, d in page["decisions"].items():
            i = int(key)
            assert i in PLAN.agents
            assert d["energy"] == plain.ticks[tick - 1].snapshot.agents[i].energy
            assert d["after"]["energy"] == sample.snapshot.agents[i].energy
            expected = next(a for a in sample.agent_actions if a.agent_id == i)
            assert d["executed"] == expected.action
            assert d["reward"] == expected.reward
            legal = dict(d["legal"])
            assert d["intended"] in legal
            assert set(legal).isdisjoint(d["blocked"])
            assert set(legal) | set(d["blocked"]) == set(Action)
            if policy == "q_learning":
                assert d["row"] is not None
                assert max(legal, key=legal.get) == d["intended"]
            else:
                assert bool(d["rule"]) == (policy == "heuristic")
                assert set(legal.values()) == {None}
    if policy == "heuristic":
        assert repo.trace(recorded.id, 51)["decisions"]["8"]["rule"] == "harvest"


def test_trace_admission(tmp_path):
    repo = Repository(tmp_path)
    exp = repo.create_experiment("Bounds", ConfigInput(seed="42").domain())
    for bad in [
        TracePlan((0, 0), 0, 1, 1),
        TracePlan((50,), 0, 1, 1),
        TracePlan((0,), 0, 1000, 1),
        TracePlan(tuple(range(50)), 0, 200, 1),
    ]:
        with pytest.raises(Conflict):
            repo.enqueue(exp.id, RunMode.BASELINE, trace=bad)
    TracePlan(tuple(range(50)), 0, 199, 1).validate(50, 200)
    with pytest.raises(ValueError):
        TracePlan(tuple(range(51)), 0, 1, 1).validate(100, 200)
    for bad_field in [{"stride": 0}, {"agents": [True]}, {"schemaVersion": 2}]:
        with pytest.raises(ValueError):
            StartRun.model_validate(
                {
                    "trace": {
                        "agents": [0],
                        "start": 0,
                        "end": 1,
                        "stride": 1,
                        **bad_field,
                    }
                }
            )
    assert repo.claim_next() is None


@pytest.mark.parametrize("cancel", [True, False])
def test_partial_retention_backup_deletion(tmp_path, cancel):
    root = tmp_path / "store"
    repo = Repository(root)
    run = play(repo, stop=5)
    with pytest.raises(Conflict):
        repo.delete_trace(run.id)
    if cancel:
        repo.finish_if_active(run.id, RunStatus.CANCELLED, "user_cancelled")
    else:
        assert Repository(root).fail_abandoned() == 1
    page = repo.trace(run.id)
    assert page["lastTick"] == 3 and page["records"] == 4
    assert repo.run(run.id).last_committed_tick == 4
    assert "decisions" not in repo.trace(run.id, 5)
    assert copy_store(root, tmp_path / "backup") == []
    assert copy_store(tmp_path / "backup", tmp_path / "restore") == []
    restored = Repository(tmp_path / "restore")
    assert restored.trace(run.id) == page
    assert restored.trace_usage()["bytes"] == page["bytes"]
    assert 0 < restored.trace_usage()["storedBytes"] < page["bytes"]
    restored.delete_trace(run.id)
    assert restored.trace(run.id)["state"] == "deleted"
    assert restored.trace_usage()["bytes"] == 0
    assert restored.run(run.id) == repo.run(run.id)
    assert restored.metrics(run.id) == repo.metrics(run.id)


def test_storage_cap_and_corruption(tmp_path, monkeypatch):
    repo = Repository(tmp_path / "store")
    monkeypatch.setattr(traces, "MAX_BYTES", 2500)
    run = play(repo)
    assert repo.run(run.id).status is RunStatus.COMPLETED
    page = repo.trace(run.id)
    assert page["state"] == "limited" and 0 < page["bytes"] <= 2500
    with closing(sqlite3.connect(repo.database)) as db, db:
        db.execute("UPDATE decision_frames SET payload=x'7b7d'")
    with pytest.raises(ArtifactUnavailable):
        repo.trace(run.id)
    assert repo.reconcile()[0].reason == "corrupt"
    assert copy_store(tmp_path / "store", tmp_path / "backup")
    assert not (tmp_path / "backup").exists()


def test_trace_between_map_samples_and_damaged_plan(tmp_path):
    repo = Repository(tmp_path)
    run = play(repo, stop=4, interval=10)
    assert run.ticks[1].snapshot is None
    assert "8" in repo.trace(run.id, 1)["decisions"]
    with closing(sqlite3.connect(repo.database)) as db, db:
        db.execute("UPDATE decision_traces SET plan='bad'")
    reopened = Repository(tmp_path)
    assert reopened.fail_abandoned() == 1
    assert reopened.reconcile()[0].reason == "corrupt"
    with pytest.raises(ArtifactUnavailable):
        reopened.trace(run.id)
    assert play(reopened, stop=2).ticks


def test_adaptive_trace_rejected(tmp_path):
    repo = Repository(tmp_path)
    config = ConfigInput(seed="42", population=10, policy="q_learning").domain()
    exp = repo.create_experiment("Adaptive", config)
    cp = repo.import_checkpoint(STUDY)
    with pytest.raises(Conflict, match="Adaptive"):
        repo.enqueue(
            exp.id, RunMode.ADAPTATION, checkpoint_id=cp.id, epsilon=0.1, trace=PLAN
        )
    assert repo.claim_next() is None


def test_v2_backup_and_upgrade(tmp_path):
    from swarmlab.storage.schema import SCHEMA_V1, SCHEMA_V2

    root = tmp_path / "v2"
    for kind in ("snapshot", "checkpoint"):
        (root / "files" / kind).mkdir(parents=True)
    with closing(sqlite3.connect(root / "swarmlab.sqlite3")) as db, db:
        for statement in (*SCHEMA_V1, *SCHEMA_V2):
            db.execute(statement)
        db.execute("PRAGMA user_version=2")
    assert copy_store(root, tmp_path / "copy") == []
    repo = Repository(tmp_path / "copy")
    assert repo.trace_usage()["runs"] == 0
    assert repo.reconcile() == []


def test_worker_stops_encoding_at_limit(tmp_path, monkeypatch):
    from swarmlab.api import runner

    encoded = []
    original = runner.frame

    def observe(*args):
        item = original(*args)
        encoded.append(item)
        return item

    monkeypatch.setattr(runner, "frame", observe)
    monkeypatch.setattr(traces, "MAX_FRAME", 1)
    repo = Repository(tmp_path)
    run = play(repo)
    assert len(encoded) == 1 and encoded[0].payload == b""
    assert repo.trace(run.id)["state"] == "limited"
    assert repo.run(run.id).status is RunStatus.COMPLETED


def test_size_integrity_and_bounded_decoder(tmp_path):
    repo = Repository(tmp_path)
    run = play(repo, stop=2)
    with closing(sqlite3.connect(repo.database)) as db, db:
        db.execute("UPDATE decision_frames SET size=length(payload)")
    with pytest.raises(ArtifactUnavailable):
        repo.trace(run.id)
    assert repo.reconcile()[0].reason == "corrupt"
    packed = traces.Frame.encode(b"x" * 1024, (1,), 1024)
    with pytest.raises(ArtifactUnavailable):
        traces.unpack(packed.payload, 128)


FULL = TracePlan(tuple(range(10)), 0, 99, 1)


def test_compare_population_and_evidence(tmp_path):
    repo = Repository(tmp_path)
    a = play(repo, trace=FULL, interval=10)
    b = play(repo, trace=FULL)
    report = compare_decisions(repo, Pair(reference=a.id, candidate=b.id))
    assert report.complete and not report.differences and not report.mismatches
    assert report.compared == repo.trace(a.id)["records"]
    assert repo.snapshot_at(a.id, 0)["tick"] is None
    assert repo.snapshot_at(a.id, 12)["tick"] == 9
    c = play(repo, "random", FULL)
    pair = Pair(reference=a.id, candidate=c.id)
    report = compare_decisions(repo, pair)
    assert report.verified_first and report.differences[0].tick == 0
    assert "decision" in report.differences[0].kinds
    assert "observation" not in report.differences[0].kinds
    assert set(k for event in report.differences for k in event.kinds) == {
        "observation",
        "decision",
        "execution",
        "outcome",
    }
    d = decode(repo.trace(a.id, 0))[0]
    assert difference(0, 0, d, d.model_copy(update={"reward": 999})).kinds == [
        "outcome"
    ]
    assert difference(0, 0, d, d.model_copy(update={"conflict": "occupied"})).kinds == [
        "execution"
    ]
    repo.delete_trace(c.id)
    assert not compare_decisions(repo, pair).compared


def test_compare_gaps_and_mismatched_starts(tmp_path):
    repo = Repository(tmp_path)
    a = play(repo)
    b = play(repo, "random", FULL)
    report = compare_decisions(repo, Pair(reference=a.id, candidate=b.id))
    assert report.differences and not report.verified_first and not report.complete
    assert all(t % 2 for t in report.shared_ticks)
    c = play(repo, "q_learning", FULL)
    report = compare_decisions(repo, Pair(reference=b.id, candidate=c.id))
    assert {"seed", "width", "height"} <= set(report.mismatches)
    assert report.differences and not report.verified_first
    partial = play(repo, trace=FULL, stop=4)
    repo.finish_if_active(partial.id, RunStatus.CANCELLED, "user_cancelled")
    report = compare_decisions(repo, Pair(reference=partial.id, candidate=b.id))
    assert report.shared_ticks == list(range(4)) and not report.complete
    assert report.verified_first


def test_decision_extinction_has_no_posthumous_actions(tmp_path):
    repo = Repository(tmp_path)
    left = play(repo, "random", FULL, energy=1)
    right = play(repo, "heuristic", FULL, energy=1)
    ends = [repo.run(i.id) for i in (left, right)]
    assert any(r.terminal_reason == "extinction" for r in ends)
    report = compare_decisions(repo, Pair(reference=left.id, candidate=right.id))
    assert report.shared_ticks
    assert max(report.shared_ticks) <= min(r.last_committed_tick for r in ends)
    assert all(event.tick in report.shared_ticks for event in report.differences)


def test_matching_frozen_policies_and_partial_population(tmp_path):
    repo = Repository(tmp_path)
    a = play(repo, "q_learning", FULL)
    b = play(repo, "q_learning", FULL)
    report = compare_decisions(repo, Pair(reference=a.id, candidate=b.id))
    assert report.complete and report.compared and not report.differences
    c = play(repo, "heuristic", TracePlan((0,), 0, 99, 1))
    d = play(repo, "random", FULL)
    pair = Pair(reference=c.id, candidate=d.id)
    report = compare_decisions(repo, pair)
    assert report.differences[0].tick == 0 and not report.verified_first
    with closing(sqlite3.connect(repo.database)) as db, db:
        db.execute(
            "UPDATE runs SET provenance=json_set(provenance,'$.python','other') "
            "WHERE id=?",
            (d.id,),
        )
    assert "python" in compare_decisions(repo, pair).mismatches
