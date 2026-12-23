"""Validated experiment configuration shared by storage and its callers."""

from dataclasses import dataclass
from enum import StrEnum

from .simulation.agents import AgentConfig
from .simulation.events import (
    EVENT_RULESET_VERSION,
    Multiplier,
    ScheduledEvent,
    validate_schedule,
)
from .simulation.world import (
    SEASONAL_WORLD_RULESET_VERSION,
    TRAVEL_WORLD_RULESET_VERSION,
    WorldConfig,
)

EXPERIMENT_SCHEMA_VERSION = 1


class PolicyKind(StrEnum):
    RANDOM = "random"
    HEURISTIC = "heuristic"
    Q_LEARNING = "q_learning"


class RunMode(StrEnum):
    BASELINE = "baseline_evaluation"
    FROZEN = "frozen_evaluation"
    ADAPTATION = "online_adaptation"


@dataclass(frozen=True, slots=True)
class ExperimentConfig:
    world: WorldConfig
    agents: AgentConfig
    policy: PolicyKind
    events: tuple[ScheduledEvent, ...] = ()
    snapshot_every: int = 100

    def __post_init__(self) -> None:
        if (
            self.world.ruleset >= SEASONAL_WORLD_RULESET_VERSION
            and self.policy is PolicyKind.Q_LEARNING
        ):
            raise ValueError(
                f"world ruleset v{self.world.ruleset} supports baseline policies"
            )
        if not isinstance(self.policy, PolicyKind):
            raise ValueError("invalid experiment policy")
        if (
            type(self.snapshot_every) is not int
            or not 1 <= self.snapshot_every <= 10_000
        ):
            raise ValueError("snapshot interval must be an integer from 1 to 10000")
        object.__setattr__(
            self,
            "events",
            validate_schedule(self.events, self.world, self.agents.duration),
        )

    def record(self) -> dict[str, object]:
        return {
            "schemaVersion": EXPERIMENT_SCHEMA_VERSION,
            "worldRulesetVersion": self.world.ruleset,
            **(
                {"seasonalRegrowth": self.world.seasonal_regrowth}
                if self.world.ruleset >= SEASONAL_WORLD_RULESET_VERSION
                else {}
            ),
            **(
                {"movementEnergyCost": self.world.movement_energy_cost}
                if self.world.ruleset == TRAVEL_WORLD_RULESET_VERSION
                else {}
            ),
            "eventRulesetVersion": EVENT_RULESET_VERSION,
            "seed": str(self.world.root_seed),
            "width": self.world.width,
            "height": self.world.height,
            "population": self.agents.population,
            "duration": self.agents.duration,
            "energyCap": self.agents.energy_cap,
            "initialEnergy": self.agents.initial_energy,
            "initialMoney": self.agents.initial_money,
            "policy": self.policy.value,
            "events": [_event_record(event) for event in self.events],
            "snapshotEvery": self.snapshot_every,
        }


def _ratio(value: Multiplier) -> dict[str, int]:
    reduced = value.value
    return {"numerator": reduced.numerator, "denominator": reduced.denominator}


def _event_record(event: ScheduledEvent) -> dict[str, object]:
    region = event.region
    market = event.market
    return {
        "eventId": event.event_id,
        "kind": event.kind.value,
        "trigger": event.trigger,
        "duration": event.duration,
        "regeneration": _ratio(event.regeneration)
        if event.regeneration is not None
        else None,
        "region": None
        if region is None
        else {
            "xMin": region.x_min,
            "xMax": region.x_max,
            "yMin": region.y_min,
            "yMax": region.y_max,
        },
        "market": None
        if market is None
        else {
            "buyPrice": _ratio(market.buy_price),
            "sellPrice": _ratio(market.sell_price),
            "wage": _ratio(market.wage),
            "jobs": _ratio(market.jobs),
        },
    }
