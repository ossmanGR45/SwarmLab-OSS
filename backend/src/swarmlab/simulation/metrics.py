"""Versioned per-tick measurements and bounded online sampling."""

from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from fractions import Fraction
from math import fsum

from .agents import Action
from .ledger import AccountKind, Commodity
from .policy import RewardComponent
from .regrowth_metrics import RegrowthReading
from .rewards import REWARD_VERSION
from .scheduler import Snapshot, StopReason, TickResult

METRIC_SCHEMA_VERSION = 1
RECOVERY_BASELINE_TICKS = 20
RECOVERY_CONFIRMATION_TICKS = 5


@dataclass(frozen=True, slots=True)
class Ratio:
    value: int | float | str | None
    numerator: int | float | None
    denominator: int
    undefined_reason: str | None = None

    @classmethod
    def measure(
        cls, numerator: int | float, denominator: int, zero_reason: str
    ) -> Ratio:
        if denominator == 0:
            return cls(None, numerator, denominator, zero_reason)
        value = (
            _fraction_value(Fraction(numerator, denominator))
            if isinstance(numerator, int)
            else numerator / denominator
        )
        return cls(value, numerator, denominator)


@dataclass(frozen=True, slots=True)
class ComponentTotal:
    name: str
    total: float
    count: int


@dataclass(frozen=True, slots=True)
class SurvivorWealth:
    median: int | float | str | None
    gini: float | None
    count: int
    undefined_reason: str | None = None


@dataclass(frozen=True, slots=True)
class TickMetrics:
    tick: int
    survival: Ratio
    mean_energy: Ratio
    median_wealth: int | float | str
    gini: float
    trade_food: int
    trade_credits: int
    food_regenerated: int
    resource_efficiency: Ratio
    cumulative_reward: Ratio
    reward_components: tuple[ComponentTotal, ...]
    active_event_ids: tuple[str, ...]
    survivor_wealth: SurvivorWealth | None = None
    schema_version: int = METRIC_SCHEMA_VERSION
    reward_version: int = REWARD_VERSION


@dataclass(frozen=True, slots=True, kw_only=True)
class RegrowthTickMetrics(TickMetrics):
    regrowth: RegrowthReading


@dataclass(frozen=True, slots=True)
class AgentActionSample:
    agent_id: int
    action: Action
    reward: float


@dataclass(frozen=True, slots=True)
class Sample:
    metrics: TickMetrics
    snapshot: Snapshot | None
    agent_actions: tuple[AgentActionSample, ...] | None = None


@dataclass(frozen=True, slots=True)
class ShockWindow:
    """Trigger and exclusive end of one prespecified shock."""

    trigger: int
    end: int

    def __post_init__(self) -> None:
        if (
            type(self.trigger) is not int
            or type(self.end) is not int
            or not 0 <= self.trigger < self.end
        ):
            raise ValueError(
                "shock window requires a nonnegative trigger and later end"
            )


@dataclass(frozen=True, slots=True)
class Recovery:
    ticks: int | None
    undefined_reason: str | None
    shock: ShockWindow | None
    baseline_ticks: int
    threshold: int | float | str | None


@dataclass(frozen=True, slots=True)
class Coverage:
    target_ticks: int
    ticks_observed: int
    snapshots_sampled: int
    terminal_reason: StopReason | None
    horizon_survival: Ratio
    resource_efficiency: Ratio
    recovery: Recovery


class MetricsCollector:
    """Measure committed market ticks without retaining the tick or grid history."""

    def __init__(
        self,
        initial: Snapshot,
        target_ticks: int,
        *,
        snapshot_every: int = 100,
        shock: ShockWindow | None = None,
        measure_survivor_wealth: bool = False,
    ) -> None:
        if initial.tick != 0 or initial.market is None or not initial.agents:
            raise ValueError(
                "metrics require a fresh market snapshot and initial cohort"
            )
        if type(target_ticks) is not int or not 1 <= target_ticks <= 10_000:
            raise ValueError("target ticks must be an integer between 1 and 10000")
        if type(snapshot_every) is not int or not 1 <= snapshot_every <= 10_000:
            raise ValueError("snapshot interval must be an integer between 1 and 10000")
        if shock is not None and shock.trigger >= target_ticks:
            raise ValueError("shock trigger must be within the run")
        self.initial = initial
        self._target = target_ticks
        self._stride = snapshot_every
        self._shock = shock
        self._measure_survivor_wealth = measure_survivor_wealth
        self._population = len(initial.agents)
        self._initial_food = self._prior_food = _food_stock(initial)
        self._next_tick = 0
        self._survivors = sum(agent.alive for agent in initial.agents)
        self._sampled = 1
        self._terminal: StopReason | None = None
        self._regenerated = self._consumed = 0
        self._reward_totals: defaultdict[str, float] = defaultdict(float)
        self._reward_counts: Counter[str] = Counter()
        self._rewards_complete = True
        self._baseline: deque[Fraction | None] = deque(maxlen=RECOVERY_BASELINE_TICKS)
        self._threshold: Fraction | None = None
        self._streak = 0
        self._recovery_ticks: int | None = None

    def record(
        self,
        result: TickResult,
        rewards: tuple[RewardComponent, ...] | None = None,
        *,
        regrowth: RegrowthReading | None = None,
    ) -> Sample:
        if (
            self._terminal is not None
            or result.tick != self._next_tick
            or result.snapshot.tick != result.tick + 1
            or result.tick >= self._target
            or result.snapshot.market is None
            or len(result.snapshot.agents) != self._population
            or (
                result.stop_reason is StopReason.TIME_LIMIT
                and result.snapshot.tick != self._target
            )
        ):
            raise ValueError("metrics require consecutive committed market ticks")
        final = result.snapshot
        living = [agent for agent in final.agents if agent.alive]
        self._survivors = len(living)
        energy = sum(agent.energy for agent in living)
        median, gini = _wealth(
            [agent.money if agent.alive else 0 for agent in final.agents]
        )
        survivor_wealth = None
        if self._measure_survivor_wealth:
            if living:
                live_median, live_gini = _wealth([agent.money for agent in living])
                survivor_wealth = SurvivorWealth(live_median, live_gini, len(living))
            else:
                survivor_wealth = SurvivorWealth(None, None, 0, "no_living_agents")

        trade_food = trade_credits = consumed = 0
        for entry in result.ledger:
            if entry.reason in (Action.BUY, Action.SELL):
                if entry.commodity is Commodity.FOOD:
                    trade_food += entry.amount
                elif entry.commodity is Commodity.CREDITS:
                    trade_credits += entry.amount
            elif (
                entry.commodity is Commodity.FOOD
                and entry.destination.kind is AccountKind.CONSUMPTION
            ):
                consumed += entry.amount
        available = self._prior_food + result.food_regenerated
        self._prior_food = _food_stock(final)
        self._regenerated += result.food_regenerated
        self._consumed += consumed

        if rewards is None:
            self._rewards_complete = False
        else:
            for reward in rewards:
                self._reward_totals[reward.name] += reward.value
                self._reward_counts[reward.name] += 1
        reward_ratio = (
            Ratio.measure(
                fsum(self._reward_totals.values()), self._population, "empty_cohort"
            )
            if self._rewards_complete
            else Ratio(None, None, self._population, "rewards_unavailable")
        )
        self._record_recovery(result.tick, energy, self._survivors)
        self._next_tick = final.tick
        self._terminal = result.stop_reason
        sampled = final.tick % self._stride == 0 or self._terminal is not None
        self._sampled += sampled
        values = (
            result.tick,
            Ratio.measure(self._survivors, self._population, "empty_cohort"),
            Ratio.measure(energy, self._survivors, "no_living_agents"),
            median,
            gini,
            trade_food,
            trade_credits,
            result.food_regenerated,
            Ratio.measure(consumed, available, "no_food_available"),
            reward_ratio,
            tuple(
                ComponentTotal(
                    name, self._reward_totals[name], self._reward_counts[name]
                )
                for name in sorted(self._reward_totals)
            ),
            result.active_event_ids,
            survivor_wealth,
        )
        metrics = (
            RegrowthTickMetrics(*values, regrowth=regrowth)
            if regrowth is not None
            else TickMetrics(*values)
        )
        return Sample(metrics, final if sampled else None)

    def coverage(self) -> Coverage:
        if self._terminal is StopReason.EXTINCTION or self._next_tick == self._target:
            survival = Ratio.measure(self._survivors, self._population, "empty_cohort")
        else:
            survival = Ratio(None, None, self._population, "horizon_unobserved")
        return Coverage(
            self._target,
            self._next_tick,
            self._sampled,
            self._terminal,
            survival,
            Ratio.measure(
                self._consumed,
                self._initial_food + self._regenerated,
                "no_food_available",
            ),
            self._recovery(),
        )

    def _record_recovery(self, tick: int, energy: int, surviving: int) -> None:
        shock = self._shock
        if shock is None or self._recovery_ticks is not None:
            return
        mean = Fraction(energy, surviving) if surviving else None
        if shock.trigger - RECOVERY_BASELINE_TICKS <= tick < shock.trigger:
            self._baseline.append(mean)
            if (
                len(self._baseline) == RECOVERY_BASELINE_TICKS
                and None not in self._baseline
            ):
                self._threshold = sum(
                    m for m in self._baseline if m is not None
                ) * Fraction(9, 200)
        elif tick >= shock.end and self._threshold is not None:
            self._streak = (
                self._streak + 1 if mean is not None and mean >= self._threshold else 0
            )
            if self._streak == RECOVERY_CONFIRMATION_TICKS:
                self._recovery_ticks = (
                    tick - RECOVERY_CONFIRMATION_TICKS + 1 - shock.end
                )

    def _recovery(self) -> Recovery:
        reason = None
        if self._shock is None:
            reason = "no_shock"
        elif self._recovery_ticks is None:
            if (
                self._threshold is None
                and self._terminal is None
                and self._shock.trigger >= RECOVERY_BASELINE_TICKS
                and self._next_tick < self._shock.trigger
            ):
                reason = "run_incomplete"
            elif self._threshold is None:
                reason = "missing_baseline"
            elif self._terminal is StopReason.EXTINCTION:
                reason = "extinction"
            elif self._next_tick == self._target:
                reason = "not_observed_by_horizon"
            else:
                reason = "run_incomplete"
        return Recovery(
            self._recovery_ticks,
            reason,
            self._shock,
            sum(mean is not None for mean in self._baseline),
            None if self._threshold is None else _fraction_value(self._threshold),
        )


def _food_stock(snapshot: Snapshot) -> int:
    assert snapshot.market is not None
    return (
        snapshot.market.food
        + sum(snapshot.world.patches.values())
        + sum(agent.food for agent in snapshot.agents)
    )


def _fraction_value(ratio: Fraction) -> int | float | str:
    if ratio.denominator == 1:
        return ratio.numerator
    try:
        return float(ratio)
    except OverflowError:
        return str(ratio)


def _wealth(balances: list[int]) -> tuple[int | float | str, float]:
    balances.sort()
    n = len(balances)
    middle = n // 2
    median: int | float | str = balances[middle]
    if n % 2 == 0:
        joined = balances[middle - 1] + balances[middle]
        whole, half = divmod(joined, 2)
        median = (
            (joined / 2 if joined.bit_length() <= 53 else f"{whole}.5")
            if half
            else whole
        )
    total = sum(balances)
    weighted = sum((2 * index - n + 1) * value for index, value in enumerate(balances))
    return median, weighted / (n * total) if total else 0.0
