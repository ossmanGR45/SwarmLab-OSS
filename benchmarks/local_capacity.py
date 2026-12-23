"""Measure reference and stress runs using isolated headless and loopback paths."""

import argparse
import hashlib
import json
import multiprocessing
import platform
import socket
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from urllib.request import ProxyHandler, Request, build_opener

import uvicorn
from swarmlab.api.app import create_app
from swarmlab.simulation.agents import AgentConfig
from swarmlab.simulation.baselines import HeuristicPolicy
from swarmlab.simulation.episode import PolicyEpisode
from swarmlab.simulation.metrics import MetricsCollector
from swarmlab.simulation.rewards import QLearningReward
from swarmlab.simulation.scheduler import Simulation
from swarmlab.simulation.world import WorldConfig
from websockets.sync.client import connect

from research.run_pilot import host_hardware, peak_rss

SEED = "201"
DIRECT_HTTP = build_opener(ProxyHandler({}))
SCENARIOS = {
    "reference": (20, 100, 100, 1000),
    "stress": (100, 500, 4, 1000),
    "smoke": (20, 50, 10, 100),
}


def scenario(case):
    width, population, stride, duration = SCENARIOS[case]
    return {
        "seed": SEED,
        "width": width,
        "height": width,
        "population": population,
        "duration": duration,
        "snapshotEvery": stride,
        "policy": "heuristic",
    }


def headless(case):
    config = scenario(case)
    seed = int(config["seed"])
    world = WorldConfig(config["width"], config["height"], seed)
    agents = AgentConfig(population=config["population"], duration=config["duration"])
    started = monotonic()
    simulation = Simulation.with_market(world, agents)
    episode = PolicyEpisode(
        simulation,
        HeuristicPolicy(),
        seed=seed,
        measure_rewards=True,
        reward=QLearningReward(agents.energy_cap),
    )
    collector = MetricsCollector(
        simulation.snapshot(), agents.duration, snapshot_every=config["snapshotEvery"]
    )
    snapshots = 1
    while simulation.stop_reason is None:
        sample = collector.record(episode.step(), episode.last_rewards)
        snapshots += sample.snapshot is not None
    wall = monotonic() - started
    rss, method = peak_rss()
    ticks = collector.coverage().ticks_observed
    return {
        "config": config,
        "ticks": ticks,
        "stop_reason": simulation.stop_reason,
        "snapshot_count": snapshots,
        "wall_seconds": wall,
        "ticks_per_second": ticks / wall,
        "peak_rss_bytes": rss,
        "peak_rss_method": method,
    }


def call(base, path, body=None):
    request = Request(
        base + "/api" + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    started = monotonic()
    with DIRECT_HTTP.open(request, timeout=15) as response:
        data = response.read()
    return json.loads(data), {"seconds": monotonic() - started, "bytes": len(data)}


def live(case):
    config = scenario(case)
    with TemporaryDirectory() as data_dir, socket.socket() as listener:
        root = Path(data_dir)
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(root),
                log_level="error",
                proxy_headers=False,
                ws_max_size=1024,
                ws_per_message_deflate=False,
            )
        )
        server_thread = Thread(target=server.run, kwargs={"sockets": [listener]})
        boot = monotonic()
        server_thread.start()
        try:
            deadline = boot + 15
            while not server.started:
                if not server_thread.is_alive() or monotonic() >= deadline:
                    raise RuntimeError("The loopback service failed to start.")
                sleep(0.01)
            startup = monotonic() - boot
            experiment, _ = call(base, "/experiments", {"name": case, "config": config})
            started = monotonic()
            receipt, _ = call(base, f"/experiments/{experiment['id']}/runs", {})
            resource = f"/runs/{receipt['id']}"
            first_snapshot = None
            frame_sizes = []
            with connect(
                f"ws://127.0.0.1:{port}/ws{resource}",
                origin=base,
                compression=None,
                proxy=None,
                open_timeout=10,
                max_size=1024 * 1024,
            ) as stream:
                deadline = started + 650
                while True:
                    raw = stream.recv(timeout=max(0, deadline - monotonic()))
                    frame_sizes.append(len(raw.encode()))
                    frame = json.loads(raw)
                    if frame["type"] == "error":
                        raise RuntimeError(frame["error"])
                    if frame["snapshot"] is not None and first_snapshot is None:
                        first_snapshot = monotonic() - started
                    if frame["type"] == "terminal":
                        break
            stream_seconds = monotonic() - started
            run = frame["run"]
            ticks = (
                run["lastCommittedTick"] if run["lastCommittedTick"] is not None else -1
            ) + 1
            files = list((root / "files" / "snapshot").glob("*.json"))
            if not files or len(files) > 256:
                raise RuntimeError(f"Unexpected snapshot file count: {len(files)}")
            file_sizes = [file.stat().st_size for file in files]
            page, page_measurement = call(base, resource + "/snapshots?limit=200")
            _, export = call(base, resource + "/export?format=json")
            rss, rss_method = peak_rss()
            return {
                "case": case,
                "path": "local",
                "config": config,
                "status": run["status"],
                "stop_reason": run["terminalReason"],
                "ticks": ticks,
                "startup_seconds": startup,
                "first_snapshot_seconds": first_snapshot,
                "terminal_seconds": stream_seconds,
                "ticks_per_second": ticks / stream_seconds,
                "service_and_client_peak_rss_bytes": rss,
                "service_and_client_peak_rss_method": rss_method,
                "frame_count": len(frame_sizes),
                "max_frame_bytes": max(frame_sizes),
                "snapshot_count": len(files),
                "snapshot_bytes": sum(file_sizes),
                "max_snapshot_bytes": max(file_sizes),
                "sqlite_bytes": (root / "swarmlab.sqlite3").stat().st_size,
                "snapshot_page": {**page_measurement, "items": len(page["items"])},
                "json_export": export,
            }
        finally:
            server.should_exit = True
            server_thread.join(timeout=15)
            if server_thread.is_alive():
                raise RuntimeError("The loopback service did not shut down.")


def isolated(command, case, timeout):
    try:
        output = subprocess.run(
            [sys.executable, *command],
            check=True,
            text=True,
            capture_output=True,
            timeout=timeout,
            encoding="utf-8",
        )
        return json.loads(output.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        stderr = getattr(error, "stderr", None)
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", errors="replace")
        return {"case": case, "failure": str(error), "stderr": stderr}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--repeat", type=int, choices=range(1, 6), default=3)
    parser.add_argument("--smoke", action="store_true", help="check one bounded case")
    parser.add_argument("--live", choices=SCENARIOS, help=argparse.SUPPRESS)
    parser.add_argument("--headless", choices=SCENARIOS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.headless:
        print(json.dumps(headless(args.headless)))
        return 0
    if args.live:
        print(json.dumps(live(args.live)))
        return 0
    if args.out is None:
        parser.error("--out is required")

    report = {
        "schema_version": 1,
        "revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "source_dirty": bool(
            subprocess.check_output(
                [
                    "git",
                    "status",
                    "--porcelain",
                    "--",
                    "backend/src",
                    "backend/uv.lock",
                    "benchmarks/local_capacity.py",
                    "research/run_pilot.py",
                ],
            )
        ),
        "lock_sha256": hashlib.sha256(Path("backend/uv.lock").read_bytes()).hexdigest(),
        "command": ["python", "-m", "benchmarks.local_capacity", *sys.argv[1:]],
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "dependencies": {
            name: version(name)
            for name in ("swarmlab", "fastapi", "uvicorn", "websockets")
        },
        "hardware": host_hardware(),
    }

    cases = []
    names = ("smoke",) if args.smoke else ("reference", "stress")
    repetitions = 1 if args.smoke else args.repeat
    for name in names:
        for repetition in range(1, repetitions + 1):
            for profile in ("headless", "live"):
                values = isolated(
                    ["-m", "benchmarks.local_capacity", f"--{profile}", name],
                    name,
                    timeout=90 if args.smoke else 680,
                )
                if (
                    args.smoke
                    and "failure" not in values
                    and (
                        values["ticks"] != 100
                        or values["snapshot_count"] != 11
                        or values["stop_reason"] != "time_limit"
                    )
                ):
                    values["failure"] = (
                        "Smoke case did not commit 100 ticks and 11 frames."
                    )
                if "failure" in values:
                    print(
                        f"{name} {profile}: {values['failure']}",
                        file=sys.stderr,
                        flush=True,
                    )
                    if values.get("stderr"):
                        print(values["stderr"], file=sys.stderr, flush=True)
                elif args.smoke:
                    print(
                        f"{profile}: {values['ticks']} ticks, "
                        f"{values['snapshot_count']} snapshots",
                        flush=True,
                    )
                cases.append(
                    {
                        "repetition": repetition,
                        "case": name,
                        "path": "local" if profile == "live" else profile,
                        **values,
                    }
                )
            print(f"{name} repetition {repetition} complete", flush=True)

    report["cases"] = cases
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return int(
        any(
            "failure" in case or case.get("status", "completed") != "completed"
            for case in cases
        )
    )


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
