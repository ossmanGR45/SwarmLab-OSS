"""Connect policies to decision snapshots and committed outcomes."""

from collections.abc import Callable
from dataclasses import replace

from .agents import Action, AgentState
from .policy import (
    ActionMask,
    Observation,
    Policy,
    RewardComponent,
    TerminalReason,
    Transition,
    observe,
)
from .randomness import MAX_ROOT_SEED
from .regrowth_metrics import RegrowthReading, measure_regrowth
from .scheduler import (
    ActionOutcome,
    Blocked,
    Simulation,
    Snapshot,
    StopReason,
    TickResult,
)

type RewardFunction = Callable[
    [Observation, ActionOutcome, TickResult], tuple[RewardComponent, ...]
]
type AgentRewards = tuple[int, tuple[RewardComponent, ...]]


class PolicyEpisode:
    """Run one simulation with a policy, delivering learning transitions on request."""

    def __init__(
        self,
        simulation: Simulation,
        policy: Policy,
        *,
        seed: int,
        learning: bool = False,
        reward: RewardFunction | None = None,
        measure_rewards: bool = False,
        measure_seasonal_exposure: bool = False,
    ) -> None:
        if simulation.snapshot().tick != 0:
            raise ValueError("a policy episode must start from a fresh simulation")
        if type(seed) is not int or not 0 <= seed <= MAX_ROOT_SEED:
            raise ValueError("policy seed must be an unsigned 64-bit integer")
        if measure_rewards and reward is None:
            raise ValueError("measured rewards require a reward function")
        policy.reset(seed)
        self.inputs: dict[int, tuple[Observation, ActionMask]] = {}
        self._simulation = simulation
        self._policy = policy
        self._learning = learning
        self._reward = reward
        self._measure_rewards = measure_rewards
        self._measure_seasonal_exposure = measure_seasonal_exposure
        self.last_regrowth: RegrowthReading | None = None
        self._last_agent_rewards: tuple[AgentRewards, ...] | None = None
        self._pending: dict[int, Transition] = {}
        self._next_tick = 0
        self._failed = False
        self._stepping = False

    @property
    def last_rewards(self) -> tuple[RewardComponent, ...] | None:
        """Reward components computed for the most recent committed tick."""
        if self._last_agent_rewards is None:
            return None
        return tuple(
            reward
            for _, components in self._last_agent_rewards
            for reward in components
        )

    @property
    def last_agent_rewards(self) -> tuple[AgentRewards, ...] | None:
        """Measured components grouped by acting agent in resolution order."""
        return self._last_agent_rewards

    def step(self, *, capture: Blocked | None = None) -> TickResult:
        if self._failed:
            raise RuntimeError("policy episode failed")
        if self._stepping:
            raise RuntimeError("policy episode is already stepping")
        if self._simulation.stop_reason is not None:
            raise RuntimeError(
                f"simulation has stopped: {self._simulation.stop_reason}"
            )

        self._stepping = True
        try:
            return self._step(capture)
        except BaseException:
            self._failed = True
            raise
        finally:
            self._stepping = False

    def _step(self, capture: Blocked | None) -> TickResult:
        observations: dict[int, tuple[Observation, ActionMask]] = {}
        decision_snapshot: Snapshot | None = None

        def prepare(
            snapshot: Snapshot, decisions: tuple[tuple[AgentState, ActionMask], ...]
        ) -> None:
            nonlocal decision_snapshot
            if self._measure_seasonal_exposure:
                decision_snapshot = snapshot
            if snapshot.tick != self._next_tick:
                raise RuntimeError("simulation advanced outside the policy episode")
            for agent, legal in decisions:
                observation = observe(
                    snapshot.tick, agent, snapshot.world, snapshot.market
                )
                observations[agent.id] = observation, legal
            for agent_id, pending in self._pending.items():
                observation, legal = observations[agent_id]
                self._policy.learn(
                    replace(
                        pending, next_observation=observation, next_legal_actions=legal
                    )
                )
            self._pending.clear()

        def choose(
            _snapshot: Snapshot, agent: AgentState, _legal: ActionMask
        ) -> Action:
            observation, mask = observations[agent.id]
            return self._policy.act(observation, mask)

        rewards: list[AgentRewards] = []

        def record(result: TickResult) -> None:
            self._record_outcomes(result, observations, rewards)

        result = self._simulation.step(
            choose,
            prepare=prepare,
            blocked=capture,
            on_resolved=record if self._learning or self._measure_rewards else None,
        )
        if capture is not None or self.inputs:
            self.inputs = {
                i: observations[i] for i in capture or () if i in observations
            }
        if decision_snapshot is not None:
            self.last_regrowth = measure_regrowth(
                decision_snapshot,
                {agent: reading[0] for agent, reading in observations.items()},
                result,
            )
        self._next_tick = result.snapshot.tick
        self._last_agent_rewards = tuple(rewards) if self._measure_rewards else None
        return result

    def _record_outcomes(
        self,
        result: TickResult,
        observations: dict[int, tuple[Observation, ActionMask]],
        rewards: list[AgentRewards],
    ) -> None:
        for outcome in result.outcomes:
            observation, legal = observations[outcome.agent_id]
            components = (
                ()
                if self._reward is None
                else self._reward(observation, outcome, result)
            )
            if self._measure_rewards:
                rewards.append((outcome.agent_id, components))
            if not self._learning:
                continue
            terminal_reason = None
            if not result.snapshot.agents[outcome.agent_id].alive:
                terminal_reason = TerminalReason.DEATH
            elif result.stop_reason is StopReason.TIME_LIMIT:
                terminal_reason = TerminalReason.TIME_LIMIT
            transition = Transition(
                observation,
                legal,
                outcome.intended,
                outcome.executed,
                outcome.conflict_reason,
                components,
                terminal_reason=terminal_reason,
            )
            if terminal_reason is None:
                self._pending[outcome.agent_id] = transition
            else:
                self._policy.learn(transition)
