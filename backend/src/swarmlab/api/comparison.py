"""Align measured run prefixes and report eligible seed-level differences."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from statistics import median
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError

from swarmlab.experiment import EXPERIMENT_SCHEMA_VERSION, PolicyKind, RunMode
from swarmlab.simulation.events import EVENT_RULESET_VERSION
from swarmlab.simulation.metrics import METRIC_SCHEMA_VERSION
from swarmlab.simulation.reporting import canonical_json
from swarmlab.simulation.rewards import REWARD_VERSION
from swarmlab.simulation.world import (
    SEASONAL_WORLD_RULESET_VERSION,
    TRAVEL_WORLD_RULESET_VERSION,
)
from swarmlab.storage.repository import Experiment, Repository, Run, RunStatus

from .boundary import ApiProblem
from .models import InputModel, MetricView, ObjectID, OutputModel, Seed, Version

MAX_RUNS_PER_GROUP = 12
MAX_METRIC_BYTES = 48 * 1024 * 1024
MAX_COMPARISON_BYTES = 8 * 1024 * 1024
_PLOT_INTERVALS = 100
_SCENARIO = (
    "worldRulesetVersion",
    "width",
    "height",
    "population",
    "duration",
    "energyCap",
    "initialEnergy",
    "initialMoney",
    "events",
)
_BUILD_KEYS = ("swarmlab", "python", "source_revision", "dependency_lock_sha256")

type MetricName = Literal[
    "survival",
    "meanEnergy",
    "medianWealth",
    "gini",
    "tradeFood",
    "tradeCredits",
    "foodRegenerated",
    "resourceEfficiency",
    "cumulativeReward",
]
type Number = int | float | str
type PairStatus = Literal[
    "matched",
    "missing_reference",
    "missing_candidate",
    "duplicate_seed",
    "mixed_conditions",
    "online_adaptation",
    "scenario_mismatch",
    "build_mismatch",
    "outcome_unavailable",
]
type RunSelection = Annotated[
    list[ObjectID], Field(min_length=1, max_length=MAX_RUNS_PER_GROUP)
]


class CompareRuns(InputModel):
    reference_run_ids: RunSelection
    candidate_run_ids: RunSelection
    metric: MetricName
    tick: int | None = Field(default=None, ge=0, le=9999, strict=True)

    @model_validator(mode="after")
    def unique_runs(self) -> Self:
        ids = self.reference_run_ids + self.candidate_run_ids
        if len(ids) != len(set(ids)):
            raise PydanticCustomError("duplicate_run", "Each run may appear only once.")
        return self


class Outcome(OutputModel):
    value: Number | None = None
    source: Literal["observed", "extinction", "unavailable"]
    undefined_reason: str | None = None


class ComparedRun(OutputModel):
    id: ObjectID
    experiment_name: str
    seed: Seed
    policy: PolicyKind
    mode: RunMode
    checkpoint_sha256: str | None
    config_sha256: str
    status: RunStatus
    target_ticks: int
    observed_ticks: int
    terminal_reason: str | None
    values: list[Number | None]
    outcome: Outcome


class Distribution(OutputModel):
    count: int
    median: Number | None = None
    minimum: Number | None = None
    maximum: Number | None = None


class ComparisonGroup(OutputModel):
    runs: list[ComparedRun]
    summary: Distribution


class SeedPair(OutputModel):
    seed: Seed
    reference_run_id: ObjectID | None
    candidate_run_id: ObjectID | None
    status: PairStatus
    difference: Number | None = None


class ComparisonResult(OutputModel):
    schema_version: Version = 1
    metric: MetricName
    tick: int
    plot_ticks: list[int]
    reference: ComparisonGroup
    candidate: ComparisonGroup
    pairs: list[SeedPair]
    difference_summary: Distribution | None


@dataclass(frozen=True, slots=True)
class CapturedRun:
    run: Run
    experiment: Experiment
    policy: PolicyKind
    checkpoint_sha256: str | None
    scenario: str

    @property
    def condition(self) -> tuple[PolicyKind, RunMode, str | None, float | None]:
        return (self.policy, self.run.mode, self.checkpoint_sha256, self.run.epsilon)


def compare_runs(repository: Repository, command: CompareRuns) -> ComparisonResult:
    reference = [_capture(repository, run_id) for run_id in command.reference_run_ids]
    candidate = [_capture(repository, run_id) for run_id in command.candidate_run_ids]
    all_runs = reference + candidate
    common_end = min(item.run.target_ticks for item in all_runs) - 1
    tick = common_end if command.tick is None else command.tick
    if tick > common_end:
        raise ApiProblem(
            422, "invalid_comparison_tick", f"Choose a tick from 0 to {common_end}."
        )
    plot_end = max(item.run.target_ticks for item in all_runs) - 1
    ticks = {
        plot_end * index // _PLOT_INTERVALS for index in range(_PLOT_INTERVALS + 1)
    }
    ticks.add(tick)
    ticks.update(
        item.run.last_committed_tick
        for item in all_runs
        if item.run.last_committed_tick is not None
    )
    plot_ticks = sorted(ticks)
    bytes_read = 0
    compared: dict[str, ComparedRun] = {}
    for capture in all_runs:
        run = capture.run
        end = run.last_committed_tick
        readings: dict[int, Outcome] = {}
        selected = (
            [] if end is None else [point for point in plot_ticks if point <= end]
        )
        for stored_tick, data, size in repository.metrics_at(run.id, selected):
            bytes_read += size
            if bytes_read > MAX_METRIC_BYTES:
                raise ApiProblem(
                    413,
                    "comparison_too_large",
                    "Comparison exceeds the measurement budget. Use fewer runs.",
                )
            _require_v1(
                data.get("schema_version"), METRIC_SCHEMA_VERSION, "metric schema"
            )
            _require_v1(data.get("reward_version"), REWARD_VERSION, "reward ruleset")
            sample = MetricView.model_validate(data)
            if sample.tick != stored_tick:
                raise ApiProblem(
                    503,
                    "results_unavailable",
                    "A committed measurement has an invalid tick.",
                )
            readings[stored_tick] = _reading(sample, command.metric)
        outcome = readings.get(tick)
        if outcome is None:
            if end is not None and tick <= end:
                outcome = Outcome(
                    source="unavailable", undefined_reason="measurement_unavailable"
                )
            elif (
                end is not None
                and command.metric == "survival"
                and run.status is RunStatus.COMPLETED
                and run.terminal_reason == "extinction"
            ):
                outcome = Outcome(value=0, source="extinction")
            else:
                outcome = Outcome(
                    source="unavailable", undefined_reason="tick_unobserved"
                )
        compared[run.id] = ComparedRun(
            id=run.id,
            experiment_name=capture.experiment.name,
            seed=run.seed,
            policy=capture.policy,
            mode=run.mode,
            checkpoint_sha256=capture.checkpoint_sha256,
            config_sha256=run.config_sha256,
            status=run.status,
            target_ticks=run.target_ticks,
            observed_ticks=0 if end is None else end + 1,
            terminal_reason=run.terminal_reason,
            values=[
                readings[point].value if point in readings else None
                for point in plot_ticks
            ],
            outcome=outcome,
        )
    pairs, difference = _pairs(reference, candidate, compared)
    return ComparisonResult(
        metric=command.metric,
        tick=tick,
        plot_ticks=plot_ticks,
        reference=_group(reference, compared),
        candidate=_group(candidate, compared),
        pairs=pairs,
        difference_summary=difference,
    )


def _capture(repository: Repository, run_id: str) -> CapturedRun:
    try:
        run = repository.run(run_id)
    except ValueError as exc:
        raise ApiProblem(
            409,
            "incompatible_comparison",
            "A selected run has an unsupported world ruleset or scenario.",
        ) from exc
    experiment = repository.experiment(run.experiment_id)
    config = experiment.config
    _require_v1(
        config.get("schemaVersion"), EXPERIMENT_SCHEMA_VERSION, "scenario schema"
    )
    if type(config.get("worldRulesetVersion")) is not int:
        raise ApiProblem(
            409,
            "incompatible_comparison",
            "A selected run has an unsupported world ruleset.",
        )
    if (
        run.world.ruleset >= SEASONAL_WORLD_RULESET_VERSION
        and type(config.get("seasonalRegrowth")) is not bool
    ):
        raise ApiProblem(
            409,
            "incompatible_comparison",
            "A selected run is missing its world ruleset regrowth mode.",
        )
    if (
        run.world.ruleset == TRAVEL_WORLD_RULESET_VERSION
        and type(config.get("movementEnergyCost")) is not int
    ):
        raise ApiProblem(
            409,
            "incompatible_comparison",
            "A selected run is missing its world ruleset v3 movement energy cost.",
        )
    _require_v1(
        config.get("eventRulesetVersion"), EVENT_RULESET_VERSION, "event ruleset"
    )
    checkpoint = (
        None if run.checkpoint_id is None else repository.checkpoint(run.checkpoint_id)
    )
    return CapturedRun(
        run,
        experiment,
        PolicyKind(str(config["policy"])),
        checkpoint.table_sha256 if checkpoint is not None else None,
        canonical_json(
            {
                **{key: config[key] for key in _SCENARIO},
                "seasonalRegrowth": run.world.seasonal_regrowth,
                "movementEnergyCost": run.world.movement_energy_cost,
            }
        ),
    )


def _require_v1(value: object, expected: int, label: str) -> None:
    if type(value) is not int or value != expected:
        raise ApiProblem(
            409,
            "incompatible_comparison",
            f"A selected run has an unsupported {label} version.",
        )


def _reading(row: MetricView, metric: MetricName) -> Outcome:
    ratio = {
        "survival": row.survival,
        "meanEnergy": row.mean_energy,
        "resourceEfficiency": row.resource_efficiency,
        "cumulativeReward": row.cumulative_reward,
    }.get(metric)
    if ratio is not None:
        if ratio.value is None:
            return Outcome(
                source="unavailable",
                undefined_reason=ratio.undefined_reason or "undefined",
            )
        return Outcome(value=ratio.value, source="observed")
    value = {
        "medianWealth": row.median_wealth,
        "gini": row.gini,
        "tradeFood": row.trade_food,
        "tradeCredits": row.trade_credits,
        "foodRegenerated": row.food_regenerated,
    }[metric]
    return Outcome(value=value, source="observed")


def _group(
    captures: list[CapturedRun], compared: dict[str, ComparedRun]
) -> ComparisonGroup:
    runs = [compared[capture.run.id] for capture in captures]
    return ComparisonGroup(
        runs=runs,
        summary=_distribution(
            [
                _fraction(run.outcome.value)
                for run in runs
                if run.outcome.value is not None
            ]
        ),
    )


def _by_seed(captures: list[CapturedRun]) -> dict[str, list[CapturedRun]]:
    by_seed: dict[str, list[CapturedRun]] = defaultdict(list)
    for capture in captures:
        by_seed[capture.run.seed].append(capture)
    return by_seed


def _pairs(
    reference: list[CapturedRun],
    candidate: list[CapturedRun],
    compared: dict[str, ComparedRun],
) -> tuple[list[SeedPair], Distribution | None]:
    left, right = _by_seed(reference), _by_seed(candidate)
    mixed = (
        len({item.condition for item in reference}) > 1
        or len({item.condition for item in candidate}) > 1
    )
    pairs, differences, scenarios = [], [], set()
    for seed in sorted(left.keys() | right.keys(), key=int):
        first, second = left.get(seed, []), right.get(seed, [])
        a = first[0] if len(first) == 1 else None
        b = second[0] if len(second) == 1 else None
        status: PairStatus
        difference = None
        if len(first) > 1 or len(second) > 1:
            status = "duplicate_seed"
        elif a is None:
            status = "missing_reference"
        elif b is None:
            status = "missing_candidate"
        else:
            va, vb = compared[a.run.id].outcome.value, compared[b.run.id].outcome.value
            status = _pair_status(a, b, mixed, va, vb)
            if status == "matched" and va is not None and vb is not None:
                delta = _fraction(vb) - _fraction(va)
                difference = _number(delta)
                differences.append(delta)
                scenarios.add(a.scenario)
        pairs.append(
            SeedPair(
                seed=seed,
                reference_run_id=None if a is None else a.run.id,
                candidate_run_id=None if b is None else b.run.id,
                status=status,
                difference=difference,
            )
        )
    return pairs, _distribution(differences) if len(scenarios) <= 1 else None


def _pair_status(
    a: CapturedRun, b: CapturedRun, mixed: bool, va: Number | None, vb: Number | None
) -> PairStatus:
    if mixed:
        return "mixed_conditions"
    if RunMode.ADAPTATION in (a.run.mode, b.run.mode):
        return "online_adaptation"
    if a.scenario != b.scenario:
        return "scenario_mismatch"
    for key in _BUILD_KEYS:
        first, second = a.run.provenance.get(key), b.run.provenance.get(key)
        if first is not None and second is not None and first != second:
            return "build_mismatch"
    if va is None or vb is None:
        return "outcome_unavailable"
    return "matched"


def _fraction(value: Number) -> Fraction:
    if isinstance(value, int):
        return Fraction(value)
    numerator, separator, denominator = str(value).partition("/")
    exact = Fraction(Decimal(numerator))
    return exact / Fraction(Decimal(denominator)) if separator else exact


def _number(value: Fraction) -> Number:
    if value.denominator == 1:
        return (
            value.numerator
            if abs(value.numerator) < 2**53
            else str(Decimal(value.numerator))
        )
    if abs(value) < 2**53:
        return float(value)
    return f"{Decimal(value.numerator)}/{Decimal(value.denominator)}"


def _distribution(values: list[Fraction]) -> Distribution:
    if not values:
        return Distribution(count=0)
    return Distribution(
        count=len(values),
        median=_number(median(values)),
        minimum=_number(min(values)),
        maximum=_number(max(values)),
    )
