"""V1 REST boundary schemas and conversion to domain configuration."""

from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)
from pydantic.alias_generators import to_camel
from pydantic_core import PydanticCustomError

from swarmlab.experiment import ExperimentConfig, PolicyKind, RunMode
from swarmlab.simulation.agents import Action, AgentConfig
from swarmlab.simulation.events import (
    EventKind,
    MarketFactors,
    Multiplier,
    Region,
    ScheduledEvent,
)
from swarmlab.simulation.world import (
    DEFAULT_MOVEMENT_ENERGY_COST,
    MAX_MOVEMENT_ENERGY_COST,
    SEASONAL_WORLD_RULESET_VERSION,
    TRAVEL_WORLD_RULESET_VERSION,
    WorldConfig,
)
from swarmlab.storage.repository import CatalogState, RunStatus

ID_PATTERN = r"^[0-9a-f]{32}$"
type ObjectID = Annotated[str, Field(pattern=ID_PATTERN)]
type Version = Annotated[int, Field(strict=True, ge=1, le=1)]
type Seed = Annotated[
    str, Field(strict=True, max_length=20, pattern=r"^(0|[1-9][0-9]{0,19})$")
]
type UnitInterval = Annotated[
    float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)
]


class InputModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", alias_generator=to_camel, serialize_by_alias=True
    )


class OutputModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, validate_by_name=True, serialize_by_alias=True
    )


class LocalLimits(OutputModel):
    schema_version: Version = 1
    active_workers: int
    queued_runs: int
    worker_timeout_seconds: int
    snapshots_per_run: int
    snapshot_bytes: int
    snapshot_bytes_per_run: int
    snapshot_page_bytes: int
    checkpoint_bytes: int
    subscribers: int
    updates_per_second: int
    stream_frame_bytes: int
    exports_in_flight: int
    export_bytes: int
    comparisons_in_flight: int
    comparison_bytes: int


class MultiplierInput(InputModel):
    numerator: int = Field(default=1, strict=True, ge=0, le=1000)
    denominator: int = Field(default=1, strict=True, ge=1, le=1000)

    def domain(self) -> Multiplier:
        return Multiplier(self.numerator, self.denominator)


class MarketInput(InputModel):
    buy_price: MultiplierInput = Field(default_factory=MultiplierInput)
    sell_price: MultiplierInput = Field(default_factory=MultiplierInput)
    wage: MultiplierInput = Field(default_factory=MultiplierInput)
    jobs: MultiplierInput = Field(default_factory=MultiplierInput)

    def domain(self) -> MarketFactors:
        return MarketFactors(
            self.buy_price.domain(),
            self.sell_price.domain(),
            self.wage.domain(),
            self.jobs.domain(),
        )


class RegionInput(InputModel):
    x_min: int = Field(strict=True, ge=0, le=100)
    y_min: int = Field(strict=True, ge=0, le=100)
    x_max: int = Field(strict=True, ge=1, le=100)
    y_max: int = Field(strict=True, ge=1, le=100)

    def domain(self) -> Region:
        return Region(self.x_min, self.y_min, self.x_max, self.y_max)


class EventInput(InputModel):
    event_id: str = Field(pattern=r"^[A-Za-z0-9._-]{1,64}$")
    kind: EventKind
    trigger: int = Field(strict=True, ge=0, le=9999)
    duration: int = Field(strict=True, ge=1, le=10_000)
    regeneration: MultiplierInput | None = None
    region: RegionInput | None = None
    market: MarketInput | None = None

    def domain(self) -> ScheduledEvent:
        return ScheduledEvent(
            self.event_id,
            self.kind,
            self.trigger,
            self.duration,
            self.regeneration.domain() if self.regeneration is not None else None,
            self.region.domain() if self.region is not None else None,
            self.market.domain() if self.market is not None else None,
        )


class ConfigInput(InputModel):
    schema_version: Version = 1
    world_ruleset_version: Annotated[
        int, Field(strict=True, ge=1, le=TRAVEL_WORLD_RULESET_VERSION)
    ] = 1
    seasonal_regrowth: Annotated[bool, Field(strict=True)] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    movement_energy_cost: (
        Annotated[int, Field(strict=True, ge=0, le=MAX_MOVEMENT_ENERGY_COST)] | None
    ) = Field(default=None, exclude_if=lambda value: value is None)
    event_ruleset_version: Version = 1
    seed: Seed
    width: int = Field(default=20, ge=10, le=100, strict=True)
    height: int = Field(default=20, ge=10, le=100, strict=True)
    population: int = Field(default=50, ge=10, le=500, strict=True)
    duration: int = Field(default=1000, ge=100, le=10_000, strict=True)
    energy_cap: int = Field(default=100, ge=1, strict=True)
    initial_energy: int = Field(default=100, ge=1, strict=True)
    initial_money: int = Field(default=50, ge=0, strict=True)
    policy: PolicyKind = PolicyKind.RANDOM
    events: list[EventInput] = Field(default_factory=list, max_length=32)
    snapshot_every: int = Field(default=100, ge=1, le=10_000, strict=True)

    @model_validator(mode="after")
    def validate_scenario(self) -> Self:
        try:
            self.domain()
        except ValueError as exc:
            raise PydanticCustomError(
                "invalid_scenario", "{reason}", {"reason": str(exc)}
            ) from exc
        return self

    def domain(self) -> ExperimentConfig:
        if (self.world_ruleset_version >= SEASONAL_WORLD_RULESET_VERSION) != (
            self.seasonal_regrowth is not None
        ):
            raise ValueError(
                "seasonalRegrowth is required for world ruleset v2 and later only"
            )
        if (self.world_ruleset_version == TRAVEL_WORLD_RULESET_VERSION) != (
            self.movement_energy_cost is not None
        ):
            raise ValueError("movementEnergyCost is required for world ruleset v3 only")
        return ExperimentConfig(
            WorldConfig(
                self.width,
                self.height,
                int(self.seed),
                ruleset=self.world_ruleset_version,
                seasonal_regrowth=self.seasonal_regrowth or False,
                movement_energy_cost=(
                    self.movement_energy_cost
                    if self.movement_energy_cost is not None
                    else DEFAULT_MOVEMENT_ENERGY_COST
                ),
            ),
            AgentConfig(
                self.population,
                self.duration,
                self.energy_cap,
                self.initial_energy,
                self.initial_money,
            ),
            self.policy,
            tuple(event.domain() for event in self.events),
            self.snapshot_every,
        )


class CreateExperiment(InputModel):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ]
    config: ConfigInput

    @field_validator("name")
    @classmethod
    def encodable_name(cls, name: str) -> str:
        name.encode("utf-8")
        return name


class TraceInput(InputModel):
    schema_version: Version = 1
    agents: list[Annotated[int, Field(strict=True, ge=0, lt=500)]] = Field(
        min_length=1, max_length=50
    )
    start: int = Field(strict=True, ge=0, lt=10000)
    end: int = Field(strict=True, ge=0, lt=10000)
    stride: int = Field(strict=True, ge=1, le=10000)


class StartRun(InputModel):
    trace: TraceInput | None = None
    policy: PolicyKind | None = None
    mode: RunMode = RunMode.BASELINE
    checkpoint_id: ObjectID | None = None
    epsilon: UnitInterval | None = None

    @model_validator(mode="after")
    def validate_mode(self) -> Self:
        if (self.mode is RunMode.BASELINE) != (self.checkpoint_id is None):
            raise PydanticCustomError(
                "invalid_run_mode", "checkpointId is required for Q-learning modes only"
            )
        if (self.mode is RunMode.ADAPTATION) != (self.epsilon is not None):
            raise PydanticCustomError(
                "invalid_run_mode", "epsilon is required for adaptation only"
            )
        return self


class ExperimentView(OutputModel):
    schema_version: Version = 1
    id: ObjectID
    name: str
    config: ConfigInput
    config_sha256: str
    created_at: str


class LibraryExperimentView(ExperimentView):
    state: CatalogState
    current_experiment_id: ObjectID
    has_run_history: bool
    active_run_id: ObjectID | None


class LibraryRunView(OutputModel):
    id: ObjectID
    policy: PolicyKind
    status: RunStatus
    created_at: str


class RunCatalogView(LibraryRunView):
    ordinal: int
    experiment_name: str
    seed: Seed


class RunView(OutputModel):
    schema_version: Version = 1
    id: ObjectID
    experiment_id: ObjectID
    config_sha256: str
    seed: Seed
    mode: RunMode
    checkpoint_id: ObjectID | None
    epsilon: float | None
    provenance: dict[str, object]
    target_ticks: int
    status: RunStatus
    last_committed_tick: int | None
    terminal_reason: str | None
    created_at: str
    updated_at: str


class CheckpointView(OutputModel):
    id: ObjectID
    population: int
    versions: dict[str, int]
    completed_episodes: int
    table_sha256: str
    created_at: str


class RatioView(OutputModel):
    value: int | float | str | None
    numerator: int | float | None
    denominator: int
    undefined_reason: str | None


class RewardComponentView(OutputModel):
    name: str
    total: float
    count: int


class SurvivorWealthView(OutputModel):
    median: int | float | str | None
    gini: float | None
    count: int
    undefined_reason: str | None


class RegrowthView(OutputModel):
    decisions: int
    local_food: int
    moves: int
    low_energy: int
    missed_meals: int
    west_stock: int
    east_stock: int


class MetricView(OutputModel):
    schema_version: Version
    reward_version: Version
    tick: int
    survival: RatioView
    mean_energy: RatioView
    median_wealth: int | float | str
    gini: float
    trade_food: int
    trade_credits: int
    food_regenerated: int
    resource_efficiency: RatioView
    cumulative_reward: RatioView
    reward_components: list[RewardComponentView]
    active_event_ids: list[str]
    survivor_wealth: SurvivorWealthView | None = None
    regrowth: RegrowthView | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class ResultCoverage(OutputModel):
    target_ticks: int
    observed_ticks: int
    first_tick: int | None
    last_tick: int | None
    snapshot_count: int
    partial: bool


class ExportManifest(OutputModel):
    schema_version: Version = 1
    revision: str
    run: RunView
    experiment: ExperimentView
    checkpoint: CheckpointView | None
    coverage: ResultCoverage


class RunExport(ExportManifest):
    metrics: list[MetricView]


class MarketView(OutputModel):
    food: int
    treasury: int
    jobs: int


class TraceOutcome(OutputModel):
    energy: int
    money: int
    food: int
    alive: bool
    position: tuple[int, int]


class DecisionView(OutputModel):
    energy: int
    food: int
    money: int
    position: tuple[int, int]
    age: int
    food_capacity: int
    action_count: int
    policy_type: str | None
    cumulative_reward: float
    food_here: int
    market_position: tuple[int, int]
    market_in_range: bool
    market: MarketView | None
    adjacent_food: dict[Action, int]
    row: int | None
    rule: str | None
    legal: list[tuple[Action, float | None]]
    blocked: dict[Action, str]
    intended: Action
    executed: Action
    conflict: str | None
    rewards: dict[str, float]
    reward: float
    after: TraceOutcome


class TracePage(OutputModel):
    schema_version: Version
    state: Literal["recorded", "limited"]
    plan: TraceInput
    records: int
    bytes: int
    last_tick: int | None
    tick: int | None = None
    decisions: dict[str, DecisionView] | None = None


class MissingTrace(OutputModel):
    schema_version: Version
    state: Literal["unavailable", "deleted"]


class TraceUsage(OutputModel):
    stored_bytes: int
    runs: int
    bytes: int
    max_agents: int
    max_decisions: int
    max_bytes: int


class PatchView(OutputModel):
    x: int
    y: int
    food: int


class AgentView(OutputModel):
    id: int
    position: tuple[int, int]
    energy: int
    money: int
    food: int
    food_capacity: int
    age: int
    policy_type: str | None
    cumulative_reward: float
    action_count: int
    alive: bool


class SnapshotState(OutputModel):
    market: MarketView
    patches: list[PatchView]
    agents: list[AgentView]


class AgentActionView(OutputModel):
    agent_id: int = Field(ge=0, le=499)
    action: Action
    reward: float = Field(allow_inf_nan=False)


class SnapshotView(OutputModel):
    schema_version: Version
    tick: int | None
    completed_ticks: int
    state: SnapshotState
    agent_actions: list[AgentActionView] | None = Field(default=None, max_length=500)


class Page[T](OutputModel):
    schema_version: Version = 1
    items: list[T]
    next_cursor: str | None


class FieldError(OutputModel):
    field: str
    code: str
    message: str | None = None


class ErrorDetail(OutputModel):
    code: str
    message: str
    fields: list[FieldError] = Field(default_factory=list)


class ErrorEnvelope(OutputModel):
    schema_version: Version = 1
    error: ErrorDetail
