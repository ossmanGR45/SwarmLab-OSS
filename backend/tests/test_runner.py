import asyncio
import json
import multiprocessing
import os
import socket
import struct
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from queue import Queue
from threading import Event, Thread
from time import monotonic, sleep
from urllib.request import Request, urlopen

import pytest
import uvicorn
from starlette.types import Message
from starlette.websockets import WebSocket
from websockets.exceptions import ConnectionClosedOK, InvalidStatus
from websockets.sync.client import connect

from swarmlab.api import runner, stream
from swarmlab.api.app import create_app
from swarmlab.api.models import ConfigInput
from swarmlab.api.service import ExperimentService
from swarmlab.experiment import RunMode
from swarmlab.simulation.agents import Action, AgentConfig
from swarmlab.simulation.checkpoints import SeedManifest, TrainingPlan, save_checkpoint
from swarmlab.simulation.metrics import MetricsCollector
from swarmlab.simulation.scheduler import Simulation
from swarmlab.simulation.training import train
from swarmlab.storage.locking import own_data_directory
from swarmlab.storage.repository import Repository, RunStatus

WAIT = 10.0


@contextmanager
def live_api(root: Path) -> Iterator[str]:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(root),
                lifespan="on",
                log_level="warning",
                proxy_headers=False,
                ws_max_size=1024,
                ws_per_message_deflate=False,
                timeout_graceful_shutdown=2,
            )
        )
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + WAIT
            while not server.started:
                assert thread.is_alive() and monotonic() < deadline
                sleep(0.01)
            yield f"127.0.0.1:{listener.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(WAIT)
            assert not thread.is_alive()


def http(host, path, payload=None, *, method="GET"):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        f"http://{host}/api{path}",
        data=body,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=WAIT) as response:
        return response.status, json.load(response)


def enqueue(host, command=None, **config):
    status, experiment = http(
        host,
        "/experiments",
        {
            "name": "Worker integration fixture",
            "config": {
                "seed": "42",
                "population": 10,
                "duration": 100,
                "snapshotEvery": 5,
                "policy": "heuristic",
                **config,
            },
        },
        method="POST",
    )
    assert status == 201
    status, run = http(
        host, f"/experiments/{experiment['id']}/runs", command or {}, method="POST"
    )
    assert status == 202 and run["status"] == "queued"
    return run


def frame(client):
    return json.loads(client.recv(timeout=WAIT))


def terminal(client):
    deadline = monotonic() + WAIT
    while monotonic() < deadline:
        message = frame(client)
        assert message["type"] != "error", message
        if message["type"] == "terminal":
            with pytest.raises(ConnectionClosedOK):
                client.recv(timeout=WAIT)
            return message
    pytest.fail("Run did not stream a terminal state.")


def test_live_completion_stream_and_reconnect(tmp_path, monkeypatch):
    paused, proceed = Event(), Event()
    commit = Repository.commit_sample

    def hold(repo, run_id, sample, **kwargs):
        if sample.metrics.tick == 6:
            paused.set()
            assert proceed.wait(WAIT)
        return commit(repo, run_id, sample, **kwargs)

    monkeypatch.setattr(Repository, "commit_sample", hold)
    with live_api(tmp_path) as host:
        run_id = enqueue(host)["id"]
        url = f"ws://{host}/ws/runs/{run_id}"
        try:
            assert paused.wait(WAIT)
            with pytest.raises(InvalidStatus) as denied:
                connect(url, origin="https://example.com", proxy=None)
            assert denied.value.response.status_code == 403

            with connect(url, origin=f"http://{host}", proxy=None) as client:
                current = frame(client)
                assert current["sequence"] == 1 and current["type"] == "status"
                assert current["run"]["lastCommittedTick"] == 5
                assert current["snapshot"]["tick"] == 4
                actions = current["snapshot"]["agentActions"]
                assert {action["agentId"] for action in actions} == set(range(10))
                assert all(
                    action["action"] and isinstance(action["reward"], float)
                    for action in actions
                )
                proceed.set()
                completed = terminal(client)
                assert completed["sequence"] > 1
                assert completed["run"]["status"] == "completed"
        finally:
            proceed.set()

        path = f"/runs/{run_id}"
        status, stored = http(host, path)
        assert status == 200 and stored == completed["run"]
        assert stored["lastCommittedTick"] == 99
        assert http(host, f"{path}/cancel", method="POST") == (200, stored)
        assert len(http(host, f"{path}/metrics?limit=200")[1]["items"]) == 100
        snapshots = http(host, f"{path}/snapshots?limit=200")[1]["items"]
        assert snapshots[0]["agentActions"] is None
        assert snapshots[1]["agentActions"] == actions
        with connect(url, proxy=None) as client:
            replayed = terminal(client)
            assert replayed["sequence"] == 1 and replayed["run"] == stored
            assert replayed["snapshot"]["completedTicks"] == 100
            assert replayed["snapshot"] == snapshots[-1]


def test_queued_and_active_cancellation_and_subscriber_limit(tmp_path, monkeypatch):
    paused, proceed = Event(), Event()
    commit = Repository.commit_sample

    def hold(repo, run_id, sample, **kwargs):
        if sample.metrics.tick == 1:
            paused.set()
            assert proceed.wait(WAIT)
        return commit(repo, run_id, sample, **kwargs)

    monkeypatch.setattr(Repository, "commit_sample", hold)
    with live_api(tmp_path) as host:
        running = enqueue(host)
        active_path = f"/runs/{running['id']}"
        url = f"ws://{host}/ws{active_path}"
        try:
            assert paused.wait(WAIT)
            queued = enqueue(host)
            queued_path = f"/runs/{queued['id']}"
            assert http(host, queued_path)[1]["status"] == "queued"
            status, cancelled = http(host, f"{queued_path}/cancel", method="POST")
            assert status == 200 and cancelled["status"] == "cancelled"
            assert cancelled["lastCommittedTick"] is None

            with ExitStack() as connections:
                clients = [
                    connections.enter_context(connect(url, proxy=None))
                    for _ in range(stream.MAX_SUBSCRIBERS)
                ]
                assert all(frame(client)["type"] == "status" for client in clients)
                with pytest.raises(InvalidStatus) as full:
                    connect(url, proxy=None)
                assert full.value.response.status_code == 403
                status, cancelled = http(host, f"{active_path}/cancel", method="POST")
                assert status == 200 and cancelled["status"] == "cancelled"
                assert cancelled["lastCommittedTick"] == 0
                proceed.set()
                for client in clients:
                    assert terminal(client)["run"] == cancelled
        finally:
            proceed.set()
        assert http(host, f"{active_path}/cancel", method="POST") == (200, cancelled)
        assert [
            row["tick"] for row in http(host, f"{active_path}/metrics")[1]["items"]
        ] == [0]


def test_worker_crash_leaves_partial_output_and_dispatches_next(tmp_path, monkeypatch):
    killed = Event()
    commit = Repository.commit_sample

    def crash(repo, run_id, sample, **kwargs):
        run = commit(repo, run_id, sample, **kwargs)
        if not killed.is_set():
            process = next(
                p
                for p in multiprocessing.active_children()
                if p.name == f"swarmlab-run-{run_id}"
            )
            process.kill()
            killed.set()
        return run

    monkeypatch.setattr(Repository, "commit_sample", crash)
    with live_api(tmp_path) as host:
        interrupted = enqueue(host)["id"]
        following = enqueue(host)["id"]
        with connect(f"ws://{host}/ws/runs/{interrupted}", proxy=None) as client:
            message = terminal(client)
        assert killed.is_set()
        assert message["run"]["status"] == "failed"
        assert message["run"]["terminalReason"] == "worker_exited"
        assert message["run"]["lastCommittedTick"] == 0
        with connect(f"ws://{host}/ws/runs/{following}", proxy=None) as client:
            assert terminal(client)["run"]["status"] == "completed"


def test_restart_reconciles_abandoned_rows_and_streams_partial_snapshot(tmp_path):
    repo = Repository(tmp_path)
    config = ConfigInput(seed="42", population=10, duration=100).domain()
    experiment = repo.create_experiment("Interrupted", config)
    running = repo.enqueue(experiment.id, RunMode.BASELINE)
    queued = repo.enqueue(experiment.id, RunMode.BASELINE)
    repo.transition(running.id, RunStatus.RUNNING)
    simulation = Simulation.with_market(config.world, config.agents)
    collector = MetricsCollector(simulation.snapshot(), 100, snapshot_every=1)
    repo.commit_initial(running.id, collector.initial)
    repo.commit_sample(
        running.id, collector.record(simulation.step(lambda *_: Action.WAIT))
    )

    with live_api(tmp_path) as host:
        with pytest.raises(RuntimeError, match="already has a supervisor"):
            with own_data_directory(tmp_path):
                pytest.fail("The live server lost its directory lock.")
        for run_id in (running.id, queued.id):
            status, recovered = http(host, f"/runs/{run_id}")
            assert status == 200 and recovered["status"] == "failed"
            assert recovered["terminalReason"] == "server_restarted"
        with connect(f"ws://{host}/ws/runs/{running.id}", proxy=None) as client:
            recovered = terminal(client)
            assert recovered["run"]["lastCommittedTick"] == 0
            assert recovered["snapshot"]["tick"] == 0


def test_worker_deadline_fails_the_job(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RUN_TIMEOUT", 0.0)
    with live_api(tmp_path) as host:
        run_id = enqueue(host)["id"]
        with connect(f"ws://{host}/ws/runs/{run_id}", proxy=None) as client:
            failed = terminal(client)["run"]
        assert (
            failed["status"] == "failed"
            and failed["terminalReason"] == "worker_timeout"
        )


@pytest.mark.skipif(os.name == "nt", reason="Windows uses message-oriented pipes")
def test_partial_ipc_frame_cannot_block_supervisor_timeout(tmp_path):
    repo = Repository(tmp_path)
    experiment = repo.create_experiment(
        "Partial frame", ConfigInput(seed="42").domain()
    )
    run = repo.enqueue(experiment.id, RunMode.BASELINE)
    assert repo.claim_next() is not None
    supervisor = runner.RunSupervisor(repo)
    received = Queue(maxsize=2)
    parent, child = multiprocessing.get_context("spawn").Pipe()
    with parent, child:
        # Write the POSIX Connection length header without the declared body.
        os.write(child.fileno(), struct.pack("!i", 32_768))
        reader = Thread(
            target=runner._receive_samples, args=(parent, received), daemon=True
        )
        reader.start()
        try:
            assert (
                supervisor._collect(parent, received, run.id, monotonic() + 0.1)
                == "worker_timeout"
            )
        finally:
            child.close()
            reader.join(WAIT)
            assert not reader.is_alive()


def test_slow_subscriber_releases_stream_after_send_deadline(tmp_path, monkeypatch):
    monkeypatch.setattr(stream, "SEND_TIMEOUT", 0.02)
    repo = Repository(tmp_path)
    experiment = repo.create_experiment("Slow viewer", ConfigInput(seed="42").domain())
    run = repo.enqueue(experiment.id, RunMode.BASELINE)
    messages = []

    async def receive() -> Message:
        return {"type": "websocket.connect"}

    async def send(message: Message) -> None:
        if message["type"] == "websocket.send":
            await asyncio.Event().wait()
        messages.append(message)

    async def watch() -> None:
        client = WebSocket({"type": "websocket"}, receive, send)
        await client.accept()
        await asyncio.wait_for(
            stream.stream_run(client, ExperimentService(repo), run.id), 1
        )

    asyncio.run(watch())
    assert messages[-1]["type"] == "websocket.close" and messages[-1]["code"] == 1013
    assert repo.run(run.id).status is RunStatus.QUEUED


def test_worker_supports_frozen_and_adaptive_checkpoint_runs(tmp_path):
    checkpoint = train(
        TrainingPlan(
            agents=AgentConfig(population=10, duration=100),
            seeds=SeedManifest(training=(1,), held_out=(42,)),
        )
    ).checkpoint
    source = tmp_path / "trained.json"
    save_checkpoint(source, checkpoint)
    repo = Repository(tmp_path)
    imported = repo.import_checkpoint(source)
    original = repo.checkpoint_bytes(imported.id)

    with live_api(tmp_path) as host:
        commands = (
            ("frozen_evaluation", "42", {}),
            ("online_adaptation", "43", {"epsilon": 0.1}),
        )
        for mode, seed, extra in commands:
            run = enqueue(
                host,
                {"mode": mode, "checkpointId": imported.id, **extra},
                policy="q_learning",
                seed=seed,
            )
            with connect(f"ws://{host}/ws/runs/{run['id']}", proxy=None) as client:
                assert terminal(client)["run"]["status"] == "completed"
            assert http(host, f"/runs/{run['id']}/metrics")[1]["items"][0][
                "rewardComponents"
            ]
    assert repo.checkpoint_bytes(imported.id) == original
