"""Measure indexing and serialization separately from worker admission and playback."""

from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from swarmlab.api.comparison import MAX_COMPARISON_BYTES
from swarmlab.api.decisions import HeadToHead, compare_decisions, launch
from swarmlab.api.models import ConfigInput
from swarmlab.api.runner import RunSupervisor
from swarmlab.storage.repository import Repository, RunStatus


def measure(population: int, duration: int, interval: int) -> None:
    with TemporaryDirectory() as directory:
        repo = Repository(Path(directory))
        config = ConfigInput(
            seed="42",
            width=12,
            height=12,
            population=population,
            duration=duration,
            snapshotEvery=interval,
        ).domain()
        exp = repo.create_experiment("Comparison profile", config)
        pair = launch(
            repo,
            exp.id,
            HeadToHead.model_validate(
                {
                    "reference": {"policy": "heuristic"},
                    "candidate": {"policy": "random"},
                    "trace": {
                        "agents": list(range(population)),
                        "start": 0,
                        "end": duration - 1,
                        "stride": 1,
                    },
                }
            ),
        )
        supervisor = RunSupervisor(repo)
        for key in (pair.reference, pair.candidate):
            active = repo.claim_next()
            assert active and active.id == key
            failure = supervisor._run(active)
            assert failure is None and repo.run(key).status is RunStatus.COMPLETED
        times = []
        for _ in range(5):
            start = perf_counter()
            report = compare_decisions(repo, pair)
            size = len(report.model_dump_json().encode())
            times.append(round((perf_counter() - start) * 1000, 1))
            assert size < MAX_COMPARISON_BYTES and report.verified_first
        print(population, duration, report.compared, size, times, median(times))
        print(next(d for d in report.differences if "decision" in d.kinds))


if __name__ == "__main__":
    measure(10, 100, 1)
    measure(50, 200, 10)
