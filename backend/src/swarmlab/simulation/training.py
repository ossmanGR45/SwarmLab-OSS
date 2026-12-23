"""Run seeded Q-learning, paired frozen evaluations and explicit adaptation."""

from dataclasses import dataclass, replace
from enum import StrEnum
from hashlib import sha256

from .agents import AgentConfig
from .baselines import BaselinePolicy, HeuristicPolicy, RandomPolicy
from .checkpoints import BuildProvenance, TrainingCheckpoint, TrainingPlan
from .episode import PolicyEpisode
from .policy import Policy
from .q_learning import QLearningPolicy
from .reporting import canonical_json, state_digest
from .rewards import QLearningReward
from .scheduler import Simulation, StopReason
from .world import WorldConfig


class RunMode(StrEnum):
    TRAINING = "training"
    FROZEN_EVALUATION = "frozen_evaluation"
    BASELINE_EVALUATION = "baseline_evaluation"
    ONLINE_ADAPTATION = "online_adaptation"


@dataclass(frozen=True, slots=True)
class EpisodeReport:
    mode: RunMode
    policy: str
    seed: str
    width: int
    height: int
    agents: AgentConfig
    epsilon: float | None
    ticks_executed: int
    surviving_agents: int
    stop_reason: StopReason
    initial_state_sha256: str
    actions_sha256: str
    input_table_sha256: str | None = None
    final_table_sha256: str | None = None


@dataclass(frozen=True, slots=True)
class TrainingResult:
    checkpoint: TrainingCheckpoint
    episodes: tuple[EpisodeReport, ...]


def train(
    plan: TrainingPlan = TrainingPlan(), *, provenance: BuildProvenance | None = None
) -> TrainingResult:
    """Train a single learner across fresh worlds and return a complete checkpoint."""
    provenance = provenance if provenance is not None else BuildProvenance.capture()
    learner = QLearningPolicy(plan.agents.population, plan.learning)
    episodes = []
    for seed, epsilon in zip(plan.seeds.training, plan.epsilon_schedule(), strict=True):
        learner.set_epsilon(epsilon)
        world = WorldConfig(plan.width, plan.height, seed)
        episodes.append(
            _run_episode(
                world, plan.agents, learner, RunMode.TRAINING, "q-learning", epsilon
            )
        )
    return TrainingResult(
        TrainingCheckpoint(plan, provenance, learner.export_table_bytes()),
        tuple(episodes),
    )


def evaluate(
    checkpoint: TrainingCheckpoint,
    seed: int,
    *,
    baseline: BaselinePolicy | None = None,
    width: int | None = None,
    height: int | None = None,
    agents: AgentConfig | None = None,
) -> EpisodeReport:
    """Run frozen Q-learning or a paired baseline on one held-out root."""
    world, agents = _scenario(checkpoint, seed, width, height, agents)
    seeds = checkpoint.plan.seeds
    if seeds.held_out and seed not in seeds.held_out:
        raise ValueError("evaluation seed is outside the declared held-out set")
    if baseline is not None:
        if not isinstance(baseline, BaselinePolicy):
            raise ValueError("invalid paired baseline policy")
        selector: Policy = (
            RandomPolicy(seed)
            if baseline is BaselinePolicy.RANDOM
            else HeuristicPolicy()
        )
        return _run_episode(
            world, agents, selector, RunMode.BASELINE_EVALUATION, baseline.value, None
        )

    learner = restore_learner(checkpoint, epsilon=0.0, frozen=True)
    report = _run_episode(
        world, agents, learner, RunMode.FROZEN_EVALUATION, "q-learning", 0.0
    )
    if learner.export_table_bytes() != checkpoint.table_bytes:
        raise RuntimeError("frozen evaluation changed the Q-table bytes")
    return replace(
        report,
        input_table_sha256=checkpoint.table_sha256,
        final_table_sha256=checkpoint.table_sha256,
    )


def adapt(
    checkpoint: TrainingCheckpoint,
    seed: int,
    *,
    epsilon: float,
    width: int | None = None,
    height: int | None = None,
    agents: AgentConfig | None = None,
) -> EpisodeReport:
    """Run a separate learning condition on a copy of the checkpoint tables."""
    world, agents = _scenario(checkpoint, seed, width, height, agents)
    if seed in checkpoint.plan.seeds.held_out:
        raise ValueError("adaptation requires a separate seed from held-out evaluation")
    learner = restore_learner(checkpoint, epsilon=epsilon, frozen=False)
    report = _run_episode(
        world, agents, learner, RunMode.ONLINE_ADAPTATION, "q-learning", epsilon
    )
    return replace(
        report,
        input_table_sha256=checkpoint.table_sha256,
        final_table_sha256=sha256(learner.export_table_bytes()).hexdigest(),
    )


def _scenario(
    checkpoint: TrainingCheckpoint,
    seed: int,
    width: int | None,
    height: int | None,
    agents: AgentConfig | None,
) -> tuple[WorldConfig, AgentConfig]:
    plan = checkpoint.plan
    world = WorldConfig(
        plan.width if width is None else width,
        plan.height if height is None else height,
        seed,
    )
    if seed in plan.seeds.training or seed in plan.seeds.tuning:
        raise ValueError("run seed overlaps the training or tuning seed set")
    agents = plan.agents if agents is None else agents
    if agents.population != plan.agents.population:
        raise ValueError(
            "run population is incompatible with the checkpoint agent ID mapping"
        )
    return world, agents


def restore_learner(
    checkpoint: TrainingCheckpoint, *, epsilon: float, frozen: bool
) -> QLearningPolicy:
    """Create a fresh policy from the checkpoint without mutating its tables."""
    config = replace(checkpoint.plan.learning, epsilon=epsilon)
    learner = QLearningPolicy(checkpoint.plan.agents.population, config, frozen=frozen)
    learner.import_table_bytes(checkpoint.table_bytes)
    return learner


def _run_episode(
    world: WorldConfig,
    agents: AgentConfig,
    policy: Policy,
    mode: RunMode,
    policy_name: str,
    epsilon: float | None,
) -> EpisodeReport:
    simulation = Simulation.with_market(world, agents)
    initial_digest = state_digest(simulation.snapshot())
    learning = mode in (RunMode.TRAINING, RunMode.ONLINE_ADAPTATION)
    episode = PolicyEpisode(
        simulation,
        policy,
        seed=world.root_seed,
        learning=learning,
        reward=QLearningReward(agents.energy_cap) if learning else None,
    )
    actions = sha256()
    while simulation.stop_reason is None:
        result = episode.step()
        tick_actions = [
            (outcome.agent_id, outcome.intended.value, outcome.executed.value)
            for outcome in result.outcomes
        ]
        actions.update((canonical_json(tick_actions) + "\n").encode("ascii"))
    final = simulation.snapshot()
    return EpisodeReport(
        mode,
        policy_name,
        str(world.root_seed),
        world.width,
        world.height,
        agents,
        epsilon,
        final.tick,
        sum(agent.alive for agent in final.agents),
        simulation.stop_reason,
        initial_digest,
        actions.hexdigest(),
    )
