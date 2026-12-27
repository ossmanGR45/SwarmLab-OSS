"""Own the local execution slot and publish samples from a spawned CPU process."""

import logging
import multiprocessing
import sys
from dataclasses import replace
from math import fsum
from multiprocessing.process import BaseProcess
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic

from swarmlab.experiment import ExperimentConfig, PolicyKind, RunMode
from swarmlab.simulation.baselines import HeuristicPolicy, RandomPolicy
from swarmlab.simulation.checkpoints import decode_checkpoint
from swarmlab.simulation.episode import PolicyEpisode
from swarmlab.simulation.metrics import AgentActionSample, MetricsCollector, Sample
from swarmlab.simulation.policy import Policy
from swarmlab.simulation.rewards import QLearningReward
from swarmlab.simulation.scheduler import Blocked, Simulation, Snapshot, StopReason
from swarmlab.simulation.training import restore_learner
from swarmlab.simulation.world import SEASONAL_WORLD_RULESET_VERSION
from swarmlab.storage import traces
from swarmlab.storage.repository import (
    Conflict,
    Repository,
    Run,
    RunStatus,
    SnapshotBudgetExceeded,
)
from swarmlab.storage.traces import TracePlan

from .models import ConfigInput
from .trace import frame

if sys.platform == "win32":
    from multiprocessing.connection import PipeConnection as WorkerConnection
else:
    from multiprocessing.connection import Connection as WorkerConnection

RUN_TIMEOUT = 600.0
STOP_GRACE = 1.0
POLL_INTERVAL = 0.1
_LOG = logging.getLogger(__name__)
type WorkerMessage = Snapshot | tuple[Sample, StopReason | None, traces.Frame | None]


class RunSupervisor:
    def __init__(self, repository: Repository) -> None:
        self._repository = repository
        self._stop = Event()
        self._thread = Thread(target=self._supervise, name="swarmlab-runner")

    def start(self) -> None:
        self._repository.fail_abandoned()
        issues = self._repository.reconcile()
        if issues:
            _LOG.warning(
                "Storage reconciliation found %d artifact issues.", len(issues)
            )
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        self._thread.join()

    def _supervise(self) -> None:
        failed: tuple[str, str] | None = None
        while not self._stop.is_set():
            try:
                if failed is not None:
                    run_id, failure = failed
                    self._repository.finish_if_active(run_id, RunStatus.FAILED, failure)
                    failed = None
                    continue
                run = self._repository.claim_next()
                if run is None:
                    self._stop.wait(POLL_INTERVAL)
                    continue
                try:
                    reason = self._run(run)
                except Exception as exc:
                    _LOG.warning("Local worker failed (%s).", type(exc).__name__)
                    reason = "worker_failed"
                if reason is not None:
                    failed = (run.id, reason)
            except Exception as exc:
                _LOG.error(
                    "Run supervision could not access storage (%s).", type(exc).__name__
                )
                self._stop.wait(1.0)
        if failed is not None:
            run_id, failure = failed
            try:
                self._repository.finish_if_active(run_id, RunStatus.FAILED, failure)
            except Exception as exc:
                _LOG.error(
                    "Could not finalize the stopped worker (%s).", type(exc).__name__
                )

    def _run(self, run: Run) -> str | None:
        config = ConfigInput.model_validate(
            self._repository.experiment(run.experiment_id).config
        ).domain()
        checkpoint = (
            None
            if run.checkpoint_id is None
            else self._repository.checkpoint_bytes(run.checkpoint_id)
        )
        if self._stop.is_set():
            return "server_shutdown"
        if self._repository.run(run.id).status.terminal:
            return None
        context = multiprocessing.get_context("spawn")
        parent, child = context.Pipe()
        process = context.Process(
            name=f"swarmlab-run-{run.id}",
            target=execute_run,
            args=(
                child,
                config,
                run.mode,
                run.epsilon,
                checkpoint,
                self._repository.trace_plan(run.id),
            ),
        )
        received: Queue[WorkerMessage | None] = Queue(maxsize=2)
        reader = Thread(target=_receive_samples, args=(parent, received))
        deadline = monotonic() + RUN_TIMEOUT
        try:
            process.start()
            child.close()
            reader.start()
            return self._collect(parent, received, run.id, deadline)
        finally:
            child.close()
            try:
                if reader.ident is not None:
                    try:
                        parent.send_bytes(b"stop")
                    except OSError:
                        pass
                _reap(process)
                if reader.ident is not None:
                    reader.join()
            finally:
                parent.close()

    def _collect(
        self,
        channel: WorkerConnection,
        received: Queue[WorkerMessage | None],
        run_id: str,
        deadline: float,
    ) -> str | None:
        while not self._stop.is_set():
            remaining = deadline - monotonic()
            if remaining <= 0:
                return "worker_timeout"
            try:
                message = received.get(timeout=min(POLL_INTERVAL, remaining))
            except Empty:
                if self._repository.run(run_id).status.terminal:
                    return None
                continue
            if message is None:
                return "worker_exited"
            if monotonic() >= deadline:
                return "worker_timeout"
            try:
                if isinstance(message, Snapshot):
                    self._repository.commit_initial(run_id, message)
                else:
                    sample, stop_reason, trace = message
                    self._repository.commit_sample(
                        run_id, sample, stop_reason=stop_reason, trace=trace
                    )
                    if stop_reason is not None:
                        return None
            except SnapshotBudgetExceeded:
                return "snapshot_budget_exceeded"
            except Conflict:
                if self._repository.run(run_id).status.terminal:
                    return None
                raise
            try:
                channel.send_bytes(b"")
            except OSError:
                return "worker_exited"
        return "server_shutdown"


def _receive_samples(
    channel: WorkerConnection, received: Queue[WorkerMessage | None]
) -> None:
    # recv can wait for a partial message. Reaping the child unblocks this thread.
    try:
        while True:
            received.put_nowait(channel.recv())
    except EOFError, OSError:
        pass
    except Exception as exc:
        _LOG.warning("Could not decode a worker sample (%s).", type(exc).__name__)
    # At most one sample and its end-of-stream marker can be pending.
    received.put_nowait(None)


def _reap(process: BaseProcess) -> None:
    if process.pid is not None:
        process.join(STOP_GRACE)
        if process.is_alive():
            process.terminate()
            process.join(STOP_GRACE)
        if process.is_alive():
            process.kill()
            process.join()
    process.close()


def execute_run(
    channel: WorkerConnection,
    config: ExperimentConfig,
    mode: RunMode,
    epsilon: float | None,
    checkpoint_bytes: bytes | None,
    trace: TracePlan | None = None,
) -> None:
    """Send one sample at a time and wait for its commit before stepping again."""
    with channel:
        try:
            _execute_episode(channel, config, mode, epsilon, checkpoint_bytes, trace)
        except EOFError, OSError:
            return  # The supervisor closed the channel or exited.


def _execute_episode(
    channel: WorkerConnection,
    config: ExperimentConfig,
    mode: RunMode,
    epsilon: float | None,
    checkpoint_bytes: bytes | None,
    trace: TracePlan | None = None,
) -> None:
    simulation = Simulation.with_market(
        config.world, config.agents, events=config.events
    )
    seed = config.world.root_seed
    learning = mode is RunMode.ADAPTATION
    policy: Policy
    if config.policy is PolicyKind.RANDOM:
        policy = RandomPolicy(seed)
    elif config.policy is PolicyKind.HEURISTIC:
        policy = HeuristicPolicy()
    else:
        if checkpoint_bytes is None:
            raise ValueError("A Q-learning run requires a checkpoint.")
        policy = restore_learner(
            decode_checkpoint(checkpoint_bytes),
            epsilon=epsilon or 0.0,
            frozen=not learning,
        )
    episode = PolicyEpisode(
        simulation,
        policy,
        seed=seed,
        learning=learning,
        measure_rewards=True,
        measure_seasonal_exposure=config.world.ruleset
        >= SEASONAL_WORLD_RULESET_VERSION,
        reward=QLearningReward(config.agents.energy_cap),
    )
    collector = MetricsCollector(
        simulation.snapshot(),
        config.agents.duration,
        snapshot_every=config.snapshot_every,
    )
    channel.send(_transmissible(collector.initial))
    if channel.recv_bytes():
        return
    remaining = traces.MAX_BYTES
    tick = 0
    while simulation.stop_reason is None:
        blocked: Blocked | None = (
            {i: {} for i in trace.agents} if trace and trace.includes(tick) else None
        )
        result = episode.step(capture=blocked)
        tick += 1
        sample = collector.record(
            result, episode.last_rewards, regrowth=episode.last_regrowth
        )
        if sample.snapshot is not None:
            totals = {
                agent_id: fsum(component.value for component in components)
                for agent_id, components in episode.last_agent_rewards or ()
            }
            sample = replace(
                sample,
                snapshot=_transmissible(sample.snapshot),
                agent_actions=tuple(
                    AgentActionSample(
                        outcome.agent_id, outcome.executed, totals[outcome.agent_id]
                    )
                    for outcome in result.outcomes
                ),
            )
        batch = None
        if blocked is not None:
            batch = frame(episode, policy, result, blocked, remaining)
            remaining -= batch.size
            if not batch.payload:
                trace = None
        channel.send((sample, result.stop_reason, batch))
        if result.stop_reason is not None or channel.recv_bytes():
            return


def _transmissible(snapshot: Snapshot) -> Snapshot:
    # The domain wraps patches in an immutable view, which cannot cross a spawn pipe.
    return replace(
        snapshot, world=replace(snapshot.world, patches=dict(snapshot.world.patches))
    )
