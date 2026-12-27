import asyncio
import csv
import json
import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import replace
from decimal import Decimal
from fractions import Fraction
from io import StringIO
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import pytest
from fastapi import FastAPI
from starlette.types import Message, Scope

from swarmlab.api import app as api_app
from swarmlab.api import comparison, exports, service
from swarmlab.api.app import create_app
from swarmlab.api.boundary import MAX_REQUEST_BYTES
from swarmlab.simulation.agents import Action, AgentConfig
from swarmlab.simulation.checkpoints import (
    BuildProvenance,
    SeedManifest,
    TrainingCheckpoint,
    TrainingPlan,
    save_checkpoint,
)
from swarmlab.simulation.metrics import MetricsCollector, Ratio
from swarmlab.simulation.q_learning import QLearningPolicy
from swarmlab.simulation.scheduler import Simulation
from swarmlab.simulation.world import WorldConfig
from swarmlab.storage import repository as persistence
from swarmlab.storage.repository import Repository, RunStatus


async def _request(
    app: FastAPI,
    method: str,
    url: str,
    payload: object = None,
    *,
    headers: tuple[tuple[str, str], ...] = (),
    chunks: tuple[bytes, ...] = (),
    before_body: Callable[[], Awaitable[None]] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    address = urlsplit(url)
    custom = [(name.encode("ascii"), value.encode("ascii")) for name, value in headers]
    if not any(name == b"host" for name, _ in custom):
        custom.append((b"host", b"127.0.0.1:8000"))
    if payload is not None:
        custom.append((b"content-type", b"application/json"))
        chunks = (json.dumps(payload).encode("utf-8"),)
    if not chunks:
        chunks = (b"",)

    scope: Scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "method": method,
        "path": address.path,
        "raw_path": address.path.encode("ascii"),
        "query_string": address.query.encode("ascii"),
        "scheme": "http",
        "headers": custom,
        "server": ("127.0.0.1", 8000),
        "client": ("127.0.0.1", 4000),
        "http_version": "1.1",
        "root_path": "",
    }
    batches = iter(enumerate(chunks))
    messages: list[Message] = []

    async def receive() -> Message:
        item = next(batches, None)
        if item is None:
            return {"type": "http.disconnect"}
        index, data = item
        return {
            "type": "http.request",
            "body": data,
            "more_body": index + 1 < len(chunks),
        }

    async def send(message: Message) -> None:
        if before_body is not None and message["type"] == "http.response.body":
            await before_body()
        messages.append(message)

    await app(scope, receive, send)
    start, *body = messages
    return (
        start["status"],
        {k.decode(): v.decode() for k, v in start["headers"]},
        b"".join(item.get("body", b"") for item in body),
    )


def request(app: FastAPI, method: str, url: str, payload: object = None, **kwargs):
    return asyncio.run(_request(app, method, url, payload, **kwargs))


def document(app: FastAPI, method: str, url: str, payload: object = None, **kwargs):
    status, headers, raw = request(app, method, url, payload, **kwargs)
    return status, json.loads(raw) if raw else None


def create_experiment(app: FastAPI, name: str = "Fixture", **config):
    status, response = document(
        app,
        "POST",
        "/api/experiments",
        {
            "name": name,
            "config": {
                "seed": "42",
                "width": 10,
                "height": 11,
                "population": 10,
                "duration": 100,
                **config,
            },
        },
    )
    assert status == 201, response
    return response


def create_run(app: FastAPI, experiment_id: str):
    status, response = document(
        app, "POST", f"/api/experiments/{experiment_id}/runs", {}
    )
    assert status == 202, response
    return response


def test_settings_report_effective_limits_without_creating_storage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "unused"
    monkeypatch.setattr(persistence, "MAX_QUEUED_RUNS", 7)
    monkeypatch.setattr(persistence, "MAX_RUN_SNAPSHOTS", 9)
    monkeypatch.setattr(api_app, "MAX_CONCURRENT_EXPORTS", 1)
    status, response = document(create_app(root), "GET", "/api/settings/limits")
    assert status == 200
    assert response["schemaVersion"] == 1
    assert response["activeWorkers"] == 1
    assert response["workerTimeoutSeconds"] == 600
    assert response["queuedRuns"] == 7
    assert response["snapshotsPerRun"] == 9
    assert response["snapshotBytesPerRun"] == 9 * response["snapshotBytes"]
    assert response["exportsInFlight"] == 1
    assert response["updatesPerSecond"] == 4
    assert not root.exists()


def test_edit_archival_and_policy_override_preserve_run_revisions(
    tmp_path: Path,
) -> None:
    app = create_app(tmp_path)
    original = create_experiment(app, "Original", policy="random")
    original_path = "/api/experiments/" + original["id"]
    old_run = create_run(app, original["id"])
    status, edited = document(
        app, "PUT", original_path, {"name": "Revised", "config": original["config"]}
    )
    assert status == 201 and edited["id"] != original["id"]
    assert edited["configSha256"] == original["configSha256"]
    assert document(app, "PUT", original_path, original)[0] == 422
    assert (
        document(
            app, "PUT", original_path, {"name": "Stale", "config": original["config"]}
        )[0]
        == 409
    )
    assert document(app, "POST", original_path + "/runs", {})[0] == 409
    path = "/api/experiments/" + edited["id"]
    assert document(app, "DELETE", path)[0] == 409
    assert document(app, "POST", path + "/archive")[0] == 409

    status, override = document(app, "POST", path + "/runs", {"policy": "heuristic"})
    assert status == 202
    assert override["experimentId"] != edited["id"]
    assert override["configSha256"] != edited["configSha256"]
    assert document(app, "GET", path)[1]["config"]["policy"] == "random"
    assert [
        item["id"] for item in document(app, "GET", "/api/experiments")[1]["items"]
    ] == [edited["id"]]
    for run in (old_run, override):
        assert document(app, "POST", f"/api/runs/{run['id']}/cancel")[0] == 200
    assert document(app, "DELETE", path)[0] == 409
    assert document(app, "POST", path + "/archive")[0] == 204
    assert document(app, "GET", "/api/experiments")[1]["items"] == []
    assert (
        document(app, "GET", "/api/experiments?archived=true")[1]["items"][0]["id"]
        == edited["id"]
    )
    first = document(app, "GET", path + "/runs?limit=1")[1]
    assert first["items"][0]["id"] == old_run["id"]
    second = document(
        app, "GET", path + "/runs?" + urlencode({"cursor": first["nextCursor"]})
    )[1]
    assert second["items"][0]["policy"] == "heuristic"
    assert document(app, "GET", original_path)[1]["currentExperimentId"] == edited["id"]
    old_export = document(app, "GET", f"/api/runs/{old_run['id']}/export?format=json")[
        1
    ]
    new_export = document(app, "GET", f"/api/runs/{override['id']}/export?format=json")[
        1
    ]
    assert old_export["experiment"] == original
    assert new_export["experiment"]["config"]["policy"] == "heuristic"
    assert document(app, "POST", path + "/runs", {})[0] == 409


def test_catalog_search_and_delete_unused_revisions(tmp_path: Path) -> None:
    app = create_app(tmp_path)
    first = create_experiment(app, "Économie one")
    second = create_experiment(app, "Économie two")
    filter_query = urlencode({"q": "économie", "limit": 1})
    first_page = document(app, "GET", "/api/experiments?" + filter_query)[1]
    assert first_page["items"][0]["id"] == first["id"]
    query = urlencode({"q": "économie", "cursor": first_page["nextCursor"]})
    assert document(app, "GET", "/api/experiments?" + query)[1]["items"] == [second]
    status, revised = document(
        app,
        "PUT",
        f"/api/experiments/{first['id']}",
        {"name": "New title", "config": first["config"]},
    )
    assert status == 201
    assert document(app, "DELETE", f"/api/experiments/{revised['id']}")[0] == 204
    for identifier in (first["id"], revised["id"]):
        assert document(app, "GET", f"/api/experiments/{identifier}")[0] == 404


def test_worker_snapshot_budget_applies_on_admission(tmp_path: Path) -> None:
    app = create_app(tmp_path)
    fits = create_experiment(app, duration=510, snapshotEvery=2)
    assert create_run(app, fits["id"])["status"] == "queued"

    too_dense = create_experiment(app, duration=511, snapshotEvery=2)
    status, response = document(
        app, "POST", f"/api/experiments/{too_dense['id']}/runs", {}
    )
    assert status == 422 and response["error"]["code"] == "snapshot_budget_exceeded"


def test_create_read_and_queue_without_starting_execution(tmp_path: Path) -> None:
    app = create_app(tmp_path)
    experiment = create_experiment(
        app,
        "  التجربة  ",
        seed="18446744073709551615",
        events=[
            {
                "eventId": "dry",
                "kind": "scarcity",
                "trigger": 1,
                "duration": 2,
                "regeneration": {"numerator": 2, "denominator": 4},
            }
        ],
    )
    identifier = experiment["id"]
    assert experiment["name"] == "التجربة"
    assert experiment["config"]["seed"] == "18446744073709551615"
    assert experiment["config"]["events"][0]["regeneration"] == {
        "numerator": 1,
        "denominator": 2,
    }
    status, detail = document(app, "GET", f"/api/experiments/{identifier}")
    assert status == 200
    assert detail == {
        **experiment,
        "state": "active",
        "currentExperimentId": identifier,
        "hasRunHistory": False,
        "activeRunId": None,
    }
    queued = create_run(app, identifier)
    assert queued["status"] == "queued" and queued["lastCommittedTick"] is None
    assert queued["configSha256"] == experiment["configSha256"]
    assert document(app, "GET", f"/api/runs/{queued['id']}") == (200, queued)
    assert document(app, "GET", f"/api/runs/{queued['id']}/metrics")[1]["items"] == []
    assert Repository(tmp_path).run(queued["id"]).status is RunStatus.QUEUED


@pytest.mark.parametrize(
    "config",
    [
        {"seed": 42},
        {"seed": "0001"},
        {"seed": "18446744073709551616"},
        {"width": True},
        {"worldRulesetVersion": 2},
        {"policy": "unknown"},
        {"checkpointPath": "path-present-but-invalid"},
        {"initialEnergy": 101},
        {
            "events": [
                {
                    "eventId": "late",
                    "kind": "economic_crisis",
                    "trigger": 1000,
                    "duration": 1,
                }
            ]
        },
    ],
)
def test_invalid_config_has_safe_field_errors(tmp_path: Path, config: dict) -> None:
    app = create_app(tmp_path)
    status, response = document(
        app,
        "POST",
        "/api/experiments",
        {"name": "Fixture", "config": {"seed": "42", **config}},
    )
    assert status == 422
    assert response["schemaVersion"] == 1
    assert response["error"]["code"] == "invalid_request"
    assert response["error"]["fields"]
    assert "path-present-but-invalid" not in str(response)


def test_keyset_limits_unknown_resources_and_cursor_scope(tmp_path: Path) -> None:
    app = create_app(tmp_path)
    a, b, c = [create_experiment(app, name) for name in ("a", "b", "c")]
    first = document(app, "GET", "/api/experiments?limit=2")[1]
    assert [item["id"] for item in first["items"]] == [a["id"], b["id"]]
    cursor = urlencode({"cursor": first["nextCursor"], "limit": 2})
    assert document(app, "GET", f"/api/experiments?{cursor}")[1]["items"] == [c]
    assert (
        document(app, "GET", f"/api/checkpoints?{cursor}")[1]["error"]["code"]
        == "invalid_cursor"
    )
    for query in ("limit=0", "limit=201", "cursor=bad-token"):
        assert document(app, "GET", f"/api/experiments?{query}")[0] == 422
    assert document(app, "GET", "/api/experiments?limit=200")[0] == 200
    assert document(app, "GET", f"/api/runs/{'0' * 32}")[0] == 404
    assert document(app, "GET", "/api/runs/bad-id")[0] == 422


def test_checkpoint_catalog_and_admission(tmp_path: Path) -> None:
    app = create_app(tmp_path / "data")
    repo = Repository(tmp_path / "data")
    file = tmp_path / "checkpoint.json"
    assets = TrainingCheckpoint(
        TrainingPlan(
            agents=AgentConfig(population=10),
            seeds=SeedManifest(training=(5,), held_out=(42,)),
        ),
        BuildProvenance.capture(),
        QLearningPolicy(10).export_table_bytes(),
    )
    save_checkpoint(file, assets)
    checkpoint = repo.import_checkpoint(file)
    catalog = document(app, "GET", "/api/checkpoints")[1]
    found = catalog["items"][0]
    assert found["id"] == checkpoint.id and found["population"] == 10
    assert "artifactId" not in found and "provenance" not in found
    scenario = create_experiment(app, policy="q_learning")
    path = f"/api/experiments/{scenario['id']}/runs"
    command = {"mode": "frozen_evaluation", "checkpointId": checkpoint.id}
    status, run = document(app, "POST", path, command)
    assert status == 202 and run["checkpointId"] == checkpoint.id
    status, exported = document(app, "GET", f"/api/runs/{run['id']}/export?format=json")
    assert status == 200 and exported["checkpoint"] == found
    assert document(app, "POST", path, {**command, "checkpointId": "0" * 32})[0] == 404
    incompatible = create_experiment(app, population=11, policy="q_learning")
    status, error = document(
        app, "POST", f"/api/experiments/{incompatible['id']}/runs", command
    )
    assert status == 409 and error["error"]["code"] == "incompatible_checkpoint"
    assert document(app, "POST", path, {**command, "localPath": str(file)})[0] == 422


def test_committed_metrics_and_byte_bounded_snapshot_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(tmp_path)
    experiment = create_experiment(app)
    queued = create_run(app, experiment["id"])
    second_run = create_run(app, experiment["id"])
    run_id = queued["id"]
    repo = Repository(tmp_path)
    repo.transition(run_id, RunStatus.RUNNING)
    simulation = Simulation.with_market(
        WorldConfig(10, 11), AgentConfig(population=10, duration=100)
    )
    collector = MetricsCollector(simulation.snapshot(), 100, snapshot_every=1)
    repo.commit_initial(run_id, collector.initial)
    for _ in range(2):
        repo.commit_sample(
            run_id, collector.record(simulation.step(lambda *_: Action.WAIT))
        )
    base = f"/api/runs/{run_id}"
    page = document(app, "GET", f"{base}/metrics?limit=1")[1]
    assert page["items"][0]["tick"] == 0
    assert (
        page["items"][0]["cumulativeReward"]["undefinedReason"] == "rewards_unavailable"
    )
    query = urlencode({"cursor": page["nextCursor"]})
    assert document(app, "GET", f"{base}/metrics?{query}")[1]["items"][0]["tick"] == 1
    assert (
        document(app, "GET", f"/api/runs/{second_run['id']}/metrics?{query}")[0] == 422
    )
    _, _, individual = request(app, "GET", f"{base}/snapshots?limit=1")
    budget = len(individual) + 50
    monkeypatch.setattr(service, "MAX_SNAPSHOT_PAGE_BYTES", budget)
    status, _, body = request(app, "GET", f"{base}/snapshots")
    assert status == 200 and len(body) <= budget
    first = json.loads(body)
    assert [snapshot["tick"] for snapshot in first["items"]] == [None]
    query = urlencode({"cursor": first["nextCursor"]})
    followup = document(app, "GET", f"{base}/snapshots?{query}")[1]
    assert [snapshot["tick"] for snapshot in followup["items"]] == [0]
    (_, ref), *_ = repo.snapshots(run_id)
    (repo.artifacts.root / ref.key).unlink()
    code, error = document(app, "GET", f"{base}/snapshots")
    assert code == 503 and error["error"]["code"] == "artifact_unavailable"
    assert ref.key not in str(error)


def test_export_round_trip_and_coverage(tmp_path: Path) -> None:
    app = create_app(tmp_path)
    seed = "18446744073709551615"
    name = '=1+1, "é"\nexample'
    experiment = create_experiment(app, name, seed=seed)
    run_id = create_run(app, experiment["id"])["id"]
    base = f"/api/runs/{run_id}"
    repo = Repository(tmp_path)
    repo.transition(run_id, RunStatus.RUNNING)
    simulation = Simulation.with_market(
        WorldConfig(10, 11, int(seed)), AgentConfig(population=10, duration=100)
    )
    collector = MetricsCollector(simulation.snapshot(), 100, snapshot_every=2)
    repo.commit_initial(run_id, collector.initial)
    sample = collector.record(simulation.step(lambda *_: Action.WAIT))
    repo.commit_sample(run_id, sample)
    second = collector.record(simulation.step(lambda *_: Action.WAIT))
    # An exact negative decimal is a text cell, while the numerator stays numeric.
    ratio = Ratio("-9007199254740993/2", -9007199254740993, 2)
    repo.commit_sample(
        run_id,
        replace(second, metrics=replace(second.metrics, cumulative_reward=ratio)),
    )
    repo.finish_if_active(run_id, RunStatus.CANCELLED, "user_cancelled")

    status, headers, raw = request(app, "GET", f"{base}/export?format=json")
    assert status == 200 and headers["content-type"] == "application/json"
    assert (
        headers["content-disposition"]
        == f'attachment; filename="swarmlab-{run_id}.json"'
    )
    assert headers["cache-control"] == "no-store"
    exported = json.loads(raw)
    assert exported["schemaVersion"] == 1
    assert exported["experiment"] == experiment
    assert exported["run"] == document(app, "GET", base)[1]
    assert exported["run"]["terminalReason"] == "user_cancelled"
    assert exported["run"]["provenance"]
    assert exported["checkpoint"] is None
    assert exported["coverage"] == {
        "targetTicks": 100,
        "observedTicks": 2,
        "firstTick": 0,
        "lastTick": 1,
        "snapshotCount": 2,
        "partial": True,
    }
    assert exported["metrics"] == document(app, "GET", f"{base}/metrics")[1]["items"]

    status, headers, raw = request(
        app, "GET", f"{base}/export?format=csv&revision={exported['revision']}"
    )
    assert status == 200 and headers["content-type"] == "text/csv; charset=utf-8"
    assert (
        headers["content-disposition"]
        == f'attachment; filename="swarmlab-{run_id}.csv"'
    )
    manifest, first, last = csv.DictReader(StringIO(raw.decode(), newline=""))
    assert [row["rowType"] for row in (manifest, first, last)] == [
        "manifest",
        "metric",
        "metric",
    ]
    assert all(row["runId"] == run_id for row in (manifest, first, last))
    assert (
        manifest["schemaVersion"] == "1"
        and manifest["revision"] == exported["revision"]
    )
    for key in ("experiment", "run", "coverage"):
        assert json.loads(manifest[key]) == exported[key]
    assert manifest["checkpoint"] == ""
    for row, metric in zip((first, last), exported["metrics"], strict=True):
        for key in (
            "tick",
            "medianWealth",
            "gini",
            "tradeFood",
            "tradeCredits",
            "foodRegenerated",
        ):
            assert Decimal(row[key]) == Decimal(str(metric[key]))
        for key in ("rewardComponents", "activeEventIds"):
            assert json.loads(row[key]) == metric[key]
    assert first["cumulativeReward.value"] == ""
    assert first["cumulativeReward.undefinedReason"] == "rewards_unavailable"
    assert last["cumulativeReward.value"] == "'-9007199254740993/2"
    assert last["cumulativeReward.numerator"] == "-9007199254740993"


def test_export_uses_the_captured_prefix_while_worker_advances(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(tmp_path)
    run_id = create_run(app, create_experiment(app)["id"])["id"]
    base = f"/api/runs/{run_id}/export"
    repo = Repository(tmp_path)
    repo.transition(run_id, RunStatus.RUNNING)
    simulation = Simulation.with_market(
        WorldConfig(10, 11), AgentConfig(population=10, duration=100)
    )
    collector = MetricsCollector(simulation.snapshot(), 100, snapshot_every=1)
    started = document(app, "GET", f"/api/runs/{run_id}/results")[1]
    repo.commit_initial(run_id, collector.initial)
    status, still_started = document(
        app, "GET", f"{base}?format=json&revision={started['revision']}"
    )
    assert status == 200 and still_started == {**started, "metrics": []}
    status, error = document(
        app, "GET", f"{base}?format=csv&revision={started['revision']}A"
    )
    assert status == 409 and error["error"]["code"] == "results_changed"
    repo.commit_sample(
        run_id, collector.record(simulation.step(lambda *_: Action.WAIT))
    )
    read = Repository.metrics

    def read_after_commit(self, *args, **kwargs):
        repo.commit_sample(
            run_id, collector.record(simulation.step(lambda *_: Action.WAIT))
        )
        repo.finish_if_active(run_id, RunStatus.CANCELLED, "user_cancelled")
        return read(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Repository, "metrics", read_after_commit)
        status, previous = document(app, "GET", f"{base}?format=json")
    assert status == 200 and previous["run"]["status"] == "running"
    assert previous["coverage"]["snapshotCount"] == 2
    assert [row["tick"] for row in previous["metrics"]] == [0]
    status, current = document(app, "GET", f"{base}?format=json")
    assert status == 200 and current["run"]["status"] == "cancelled"
    assert current["coverage"]["snapshotCount"] == 3
    assert [row["tick"] for row in current["metrics"]] == [0, 1]
    assert document(
        app, "GET", f"{base}?format=json&revision={previous['revision']}"
    ) == (200, previous)


@pytest.mark.parametrize("format", ["csv", "json"])
def test_export_empty_runs_and_exact_size_ceiling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, format: str
) -> None:
    app = create_app(tmp_path)
    run_id = create_run(app, create_experiment(app, "Été 🐝")["id"])["id"]
    base = f"/api/runs/{run_id}/export?format="
    status, _, raw = request(app, "GET", base + format)
    assert status == 200
    if format == "json":
        parsed = json.loads(raw)
        assert parsed["run"]["status"] == "queued" and parsed["metrics"] == []
        assert parsed["coverage"]["partial"] and parsed["coverage"]["lastTick"] is None
    else:
        (row,) = csv.DictReader(StringIO(raw.decode(), newline=""))
        assert row["rowType"] == "manifest"
        assert json.loads(row["coverage"])["observedTicks"] == 0
    monkeypatch.setattr(exports, "MAX_EXPORT_BYTES", len(raw))
    assert request(app, "GET", base + format)[0] == 200
    monkeypatch.setattr(exports, "MAX_EXPORT_BYTES", len(raw) - 1)
    status, headers, raw = request(app, "GET", base + format)
    assert status == 413 and json.loads(raw)["error"]["code"] == "export_too_large"
    assert "content-disposition" not in headers
    assert document(app, "GET", f"/api/runs/{run_id}/results")[0] == 200
    assert document(app, "GET", base + "xlsx")[0] == 422
    assert (
        document(app, "GET", f"/api/runs/{'a' * 32}/export?format={format}")[0] == 404
    )


def test_export_slot_stays_held_until_response_finishes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api_app, "MAX_CONCURRENT_EXPORTS", 1)
    app = create_app(tmp_path)
    run_id = create_run(app, create_experiment(app)["id"])["id"]
    url = f"/api/runs/{run_id}/export?format=json"

    async def exercise() -> None:
        sending, release = asyncio.Event(), asyncio.Event()

        async def pause_send() -> None:
            sending.set()
            await release.wait()

        export = asyncio.create_task(_request(app, "GET", url, before_body=pause_send))
        try:
            await asyncio.wait_for(sending.wait(), timeout=5)
            status, _, body = await _request(app, "GET", url)
            assert status == 429 and json.loads(body)["error"]["code"] == "export_busy"
        finally:
            release.set()
        assert (await export)[0] == 200
        assert (await _request(app, "GET", url))[0] == 200

    asyncio.run(exercise())


def _comparison_run(
    app: FastAPI, repo: Repository, seed: str, samples: int, **settings
) -> str:
    experiment = create_experiment(app, seed=seed, **settings)
    run_id = create_run(app, experiment["id"])["id"]
    repo.transition(run_id, RunStatus.RUNNING)
    energy = settings.get("initialEnergy", 100)
    simulation = Simulation.with_market(
        WorldConfig(10, 11, int(seed)),
        AgentConfig(population=10, duration=100, initial_energy=energy),
    )
    collector = MetricsCollector(simulation.snapshot(), 100)
    for _ in range(samples):
        result = simulation.step(lambda *_: Action.WAIT)
        repo.commit_sample(
            run_id, collector.record(result), stop_reason=result.stop_reason
        )
        if result.stop_reason is not None:
            break
    else:
        repo.finish_if_active(run_id, RunStatus.CANCELLED, "user_cancelled")
    return run_id


def test_run_catalog_search_preserves_recorded_names_and_archived_runs(
    tmp_path: Path,
) -> None:
    app = create_app(tmp_path)
    repo = Repository(tmp_path)
    old = _comparison_run(app, repo, "42", 1, name="Élan scenario", policy="heuristic")
    new = _comparison_run(app, repo, "89", 1, name="Élan scenario")
    _comparison_run(app, repo, "3", 1, name="Other")
    old_experiment = repo.run(old).experiment_id
    assert document(app, "POST", f"/api/experiments/{old_experiment}/archive")[0] == 204

    status, first = document(app, "GET", "/api/runs?q=%C3%89LAN&limit=1")
    assert status == 200
    assert first["items"][0]["id"] == new
    assert first["items"][0]["seed"] == "89"
    assert first["nextCursor"]

    cursor = first["nextCursor"]
    status, second = document(
        app, "GET", f"/api/runs?q=%C3%89LAN&limit=1&cursor={cursor}"
    )
    assert status == 200 and second["nextCursor"] is None
    status, named = document(app, "GET", f"/api/runs/{old}/catalog-entry")
    assert status == 200 and second["items"] == [named]
    assert named["id"] == old and named["experimentName"] == "Élan scenario"
    assert named["policy"] == "heuristic" and named["seed"] == "42"
    assert named["ordinal"] < first["items"][0]["ordinal"]
    assert document(app, "GET", f"/api/runs?q=Other&cursor={cursor}")[0] == 422


def test_comparison_aligns_stored_ticks_and_keeps_incomplete_pairs(
    tmp_path: Path,
) -> None:
    app = create_app(tmp_path)
    repo = Repository(tmp_path)
    reference = [
        _comparison_run(app, repo, "42", 3),
        _comparison_run(app, repo, "7", 3),
    ]
    candidate = [
        _comparison_run(app, repo, "42", 2, policy="heuristic"),
        _comparison_run(app, repo, "7", 1, policy="heuristic"),
        _comparison_run(app, repo, "9", 2, policy="heuristic"),
    ]
    command = {
        "referenceRunIds": reference,
        "candidateRunIds": candidate,
        "metric": "meanEnergy",
        "tick": 1,
    }
    status, result = document(app, "POST", "/api/comparisons", command)
    assert status == 200 and result["schemaVersion"] == 1 and result["tick"] == 1
    assert result["plotTicks"] == list(range(100))
    assert result["reference"]["summary"]["count"] == 2
    assert result["candidate"]["summary"]["count"] == 2
    runs = result["reference"]["runs"] + result["candidate"]["runs"]
    for run in runs:
        stored = document(app, "GET", f"/api/runs/{run['id']}/metrics")[1]["items"]
        expected = [item["meanEnergy"]["value"] for item in stored]
        assert run["values"][: len(stored)] == expected
        assert run["values"][len(stored) :] == [None] * (100 - len(stored))
        assert run["observedTicks"] == len(stored) and run["status"] == "cancelled"
        assert run["outcome"]["value"] == (expected[1] if len(expected) > 1 else None)
    assert [(pair["seed"], pair["status"]) for pair in result["pairs"]] == [
        ("7", "outcome_unavailable"),
        ("9", "missing_reference"),
        ("42", "matched"),
    ]
    assert result["differenceSummary"] == {
        "count": 1,
        "median": 0,
        "minimum": 0,
        "maximum": 0,
    }
    status, absent = document(
        app, "POST", "/api/comparisons", {**command, "metric": "cumulativeReward"}
    )
    assert status == 200 and absent["differenceSummary"]["count"] == 0
    assert (
        absent["reference"]["runs"][0]["outcome"]["undefinedReason"]
        == "rewards_unavailable"
    )


def test_comparison_extinction_and_mixed_versions(tmp_path: Path) -> None:
    app = create_app(tmp_path)
    repo = Repository(tmp_path)
    left = _comparison_run(app, repo, "42", 1, initialEnergy=1)
    right = _comparison_run(app, repo, "42", 1, policy="heuristic", initialEnergy=1)
    command = {
        "referenceRunIds": [left],
        "candidateRunIds": [right],
        "metric": "survival",
    }
    status, result = document(app, "POST", "/api/comparisons", command)
    assert status == 200 and result["tick"] == 99
    run = result["reference"]["runs"][0]
    assert run["terminalReason"] == "extinction" and run["observedTicks"] == 1
    assert run["values"] == [0] + [None] * 99
    assert run["outcome"] == {
        "value": 0,
        "source": "extinction",
        "undefinedReason": None,
    }
    assert result["pairs"][0]["status"] == "matched"
    assert (
        document(
            app, "POST", "/api/comparisons", {**command, "candidateRunIds": [left]}
        )[0]
        == 422
    )
    assert document(app, "POST", "/api/comparisons", {**command, "tick": 100})[0] == 422

    with sqlite3.connect(repo.database) as connection:
        connection.execute(
            "UPDATE metric_samples SET metrics=json_set(metrics, '$.schema_version', 2)"
            " WHERE run_id=?",
            (right,),
        )
    status, error = document(app, "POST", "/api/comparisons", command)
    assert status == 409 and error["error"]["code"] == "incompatible_comparison"
    with sqlite3.connect(repo.database) as connection:
        connection.execute(
            "UPDATE experiments SET config=json_set(config, '$.worldRulesetVersion', 2)"
            " WHERE id=?",
            (repo.run(right).experiment_id,),
        )
    status, error = document(app, "POST", "/api/comparisons", command)
    assert status == 409 and "world ruleset" in error["error"]["message"]
    experiment_id = repo.run(right).experiment_id
    for unsupported in ("99", "true"):
        with sqlite3.connect(repo.database) as connection:
            connection.execute(
                "UPDATE experiments SET config=json_set("
                "config, '$.worldRulesetVersion', json(?))"
                " WHERE id=?",
                (unsupported, experiment_id),
            )
        status, error = document(app, "POST", "/api/comparisons", command)
        assert status == 409 and error["error"]["code"] == "incompatible_comparison"
        assert "world ruleset" in error["error"]["message"]


def test_comparison_labels_scenario_mismatch_and_bounds_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(tmp_path)
    repo = Repository(tmp_path)
    left = _comparison_run(app, repo, "42", 1)
    right = _comparison_run(app, repo, "42", 1, initialEnergy=99)
    command = {
        "referenceRunIds": [left],
        "candidateRunIds": [right],
        "metric": "meanEnergy",
        "tick": 0,
    }
    status, result = document(app, "POST", "/api/comparisons", command)
    assert status == 200 and result["pairs"][0]["status"] == "scenario_mismatch"
    assert result["reference"]["summary"]["count"] == 1
    assert result["differenceSummary"]["count"] == 0
    monkeypatch.setattr(comparison, "MAX_METRIC_BYTES", 0)
    status, error = document(app, "POST", "/api/comparisons", command)
    assert status == 413 and error["error"]["code"] == "comparison_too_large"


def test_comparison_preserves_exact_wide_summary_values() -> None:
    value = 9 * 10**4299
    summary = comparison._distribution([Fraction(value), Fraction(value + 1)])
    expected = Fraction(2 * value + 1, 2)
    assert isinstance(summary.median, str)
    assert comparison._fraction(summary.median) == expected
    assert comparison._fraction(f"{value}.5") == expected


def test_loopback_policy_and_streamed_body_limit(tmp_path: Path) -> None:
    app = create_app(tmp_path)
    for host in (
        "remote.example",
        "localhost.evil.example",
        "127.0.0.1:65536",
        "[::2]",
    ):
        status, error = document(
            app, "GET", "/api/experiments", headers=(("host", host),)
        )
        assert status == 403 and error["error"]["code"] == "host_denied"
    assert (
        document(app, "GET", "/api/experiments", headers=(("host", "[::1]:8000"),))[0]
        == 200
    )
    assert (
        document(
            app,
            "GET",
            "/api/experiments",
            headers=(("host", "localhost"), ("host", "127.0.0.1")),
        )[0]
        == 403
    )
    assert (
        document(app, "GET", "/api/experiments", headers=(("origin", "null"),))[0]
        == 403
    )
    allowed = (
        ("origin", "http://127.0.0.1:5173"),
        ("access-control-request-method", "POST"),
        ("access-control-request-headers", "content-type"),
    )
    status, response_headers, _ = request(
        app, "OPTIONS", "/api/experiments", headers=allowed
    )
    assert (
        status == 204
        and response_headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
    )
    code, rejected = document(
        app,
        "OPTIONS",
        "/api/experiments",
        headers=(*allowed[:2], ("access-control-request-headers", "authorization")),
    )
    assert code == 403 and rejected["error"]["code"] == "preflight_denied"
    code, large = document(
        app, "POST", "/api/experiments", chunks=(b"x" * MAX_REQUEST_BYTES, b"y")
    )
    assert code == 413 and large["error"]["code"] == "body_too_large"


def test_queue_limit_and_disallowed_origin_do_not_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(persistence, "MAX_QUEUED_RUNS", 1)
    app = create_app(tmp_path)
    status, error = document(
        app,
        "POST",
        "/api/experiments",
        {"name": "Rejected", "config": {"seed": "42"}},
        headers=(("origin", "https://site.example"),),
    )
    assert status == 403 and error["error"]["code"] == "origin_denied"
    assert document(app, "GET", "/api/experiments")[1]["items"] == []
    experiment = create_experiment(app)
    create_run(app, experiment["id"])
    status, error = document(
        app, "POST", f"/api/experiments/{experiment['id']}/runs", {}
    )
    assert status == 429 and error["error"]["code"] == "queue_full"


def test_error_envelopes_keep_cors_and_cross_field_guidance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(tmp_path)
    origin = "http://127.0.0.1:5173"
    headers = (("origin", origin),)
    status, error = document(
        app,
        "POST",
        "/api/experiments",
        {
            "name": "Bad relationship",
            "config": {"seed": "42", "energyCap": 50, "initialEnergy": 60},
        },
        headers=headers,
    )
    assert status == 422
    field = error["error"]["fields"][0]
    assert field["code"] == "invalid_scenario" and "energy_cap" in field["message"]
    status, error = document(
        app,
        "POST",
        "/api/experiments",
        headers=(*headers, ("content-type", "application/json")),
        chunks=(b"{\xff}",),
    )
    assert status == 400 and error["error"]["code"] == "invalid_body"

    def fault(*args: object) -> None:
        raise RuntimeError("private detail should not reach the client")

    monkeypatch.setattr(Repository, "experiments", fault)
    status, response_headers, raw = request(
        app, "GET", "/api/experiments", headers=headers
    )
    assert status == 500 and response_headers["access-control-allow-origin"] == origin
    assert json.loads(raw)["error"]["code"] == "internal_error"
    assert b"private detail" not in raw


def test_trace_rest_boundaries_and_export_identity(tmp_path):
    app = create_app(tmp_path)
    experiment = create_experiment(app)
    path = f"/api/experiments/{experiment['id']}/runs"
    plan = {"start": 0, "end": 99, "agents": [1], "stride": 2}
    assert document(app, "POST", path, {"trace": {**plan, "agents": [10]}})[0] == 409
    status, run = document(app, "POST", path, {"trace": plan})
    assert status == 202 and run["configSha256"] == experiment["configSha256"]
    base = f"/api/runs/{run['id']}"
    assert document(app, "GET", base + "/trace")[1]["lastTick"] is None
    assert document(app, "GET", base + "/trace?tick=-1")[0] == 422
    assert document(app, "DELETE", base + "/trace")[0] == 409
    assert document(app, "POST", base + "/cancel", {})[0] == 200
    export = base + "/export?format=json"
    status, before = document(app, "GET", export)
    assert status == 200 and "trace" not in json.dumps(before)
    assert document(app, "DELETE", base + "/trace")[0] == 204
    assert document(app, "GET", base + "/trace")[1]["state"] == "deleted"
    assert document(app, "GET", export)[1] == before


def test_match_admission_is_atomic(tmp_path, monkeypatch):
    app = create_app(tmp_path)
    exp = create_experiment(app, policy="random", population=10, duration=100)
    route = f"/api/experiments/{exp['id']}/head-to-head"
    payload = {
        "reference": {"policy": "heuristic"},
        "candidate": {"policy": "q_learning"},
        "trace": {"agents": [0], "start": 0, "end": 99, "stride": 1},
    }
    assert document(app, "POST", route, payload)[0] == 409
    assert document(app, "GET", "/api/runs")[1]["items"] == []
    payload["candidate"] = {"policy": "random"}
    with monkeypatch.context() as m:
        m.setattr(persistence, "MAX_QUEUED_RUNS", 1)
        assert document(app, "POST", route, payload)[0] == 429
    assert document(app, "GET", "/api/runs")[1]["items"] == []
    status, pair = document(app, "POST", route, payload)
    assert status == 202 and pair["reference"] != pair["candidate"]
    assert document(app, "POST", "/api/comparisons/decisions", pair)[0] == 409
    for run_id in pair.values():
        assert document(app, "GET", f"/api/runs/{run_id}/trace")[1]["plan"][
            "agents"
        ] == [0]
        assert document(app, "GET", f"/api/runs/{run_id}/snapshot-at?tick=0")[1] == {
            "snapshot": None
        }
