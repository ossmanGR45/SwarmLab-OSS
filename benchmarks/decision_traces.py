"""Compare local worker and durable commit time with decision capture off and on."""

from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from swarmlab.api.models import ConfigInput
from swarmlab.api.runner import RunSupervisor
from swarmlab.experiment import RunMode
from swarmlab.storage.repository import Repository, RunStatus
from swarmlab.storage.traces import TracePlan


def measure(population: int, duration: int, interval: int) -> None:
    config = ConfigInput(
        seed="42",
        width=12,
        height=12,
        policy="heuristic",
        population=population,
        duration=duration,
        snapshotEvery=interval,
    ).domain()
    plan = TracePlan(tuple(range(population)), 0, duration - 1, 1)
    totals: dict[bool, list[float]] = {False: [], True: []}
    for first in (False, True, False, True):
        for enabled in (first, not first):
            with TemporaryDirectory() as directory:
                repo = Repository(Path(directory))
                experiment = repo.create_experiment("Trace profile", config)
                run = repo.enqueue(
                    experiment.id, RunMode.BASELINE, trace=plan if enabled else None
                )
                supervisor = RunSupervisor(repo)
                active = repo.claim_next()
                assert active is not None
                start = perf_counter()
                failure = supervisor._run(active)
                elapsed = perf_counter() - start
                assert (
                    failure is None and repo.run(run.id).status is RunStatus.COMPLETED
                )
                data = repo.trace(run.id)
                if enabled:
                    assert data["state"] == "recorded"
                totals[enabled].append(elapsed)
                print(
                    population,
                    duration,
                    enabled,
                    round(elapsed, 3),
                    data.get("records", 0),
                    data.get("bytes", 0),
                    flush=True,
                )
    off, on = median(totals[False]), median(totals[True])
    print(f"Median {off:.3f}s off, {on:.3f}s on, {(on / off - 1) * 100:+.1f}%")


if __name__ == "__main__":
    measure(10, 100, 1)
    measure(50, 200, 10)
