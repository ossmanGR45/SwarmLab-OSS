"""Validated v1 event schedules and deterministic tick modifiers."""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from math import floor, prod
from types import MappingProxyType

from .economy import (
    BASE_MARKET_TERMS,
    BUY_PRICE,
    JOBS_PER_TICK,
    SELL_PRICE,
    WAGE,
    MarketTerms,
)
from .world import PATCH_REGENERATION, Coordinate, WorldConfig

EVENT_RULESET_VERSION = 1
MAX_EVENTS = 32
MAX_EVENT_DURATION = 10_000
MAX_FACTOR = 4
_EVENT_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")


class EventKind(StrEnum):
    SCARCITY = "scarcity"
    RECOVERY = "recovery"
    LOCALIZED_SHORTAGE = "localized_shortage"
    ECONOMIC_CRISIS = "economic_crisis"


@dataclass(frozen=True, slots=True)
class Multiplier:
    numerator: int = 1
    denominator: int = 1

    def __post_init__(self) -> None:
        if (
            type(self.numerator) is not int
            or not 0 <= self.numerator <= 1_000
            or type(self.denominator) is not int
            or not 1 <= self.denominator <= 1_000
        ):
            raise ValueError(
                "event multiplier needs a numerator 0–1000 and denominator 1–1000"
            )
        if self.numerator > MAX_FACTOR * self.denominator:
            raise ValueError("event multiplier must be at most 4")

    @property
    def value(self) -> Fraction:
        return Fraction(self.numerator, self.denominator)


@dataclass(frozen=True, slots=True)
class Region:
    x_min: int
    y_min: int
    x_max: int
    y_max: int

    def __post_init__(self) -> None:
        coordinates = (self.x_min, self.y_min, self.x_max, self.y_max)
        if (
            any(type(value) is not int for value in coordinates)
            or not 0 <= self.x_min < self.x_max
            or not 0 <= self.y_min < self.y_max
        ):
            raise ValueError(
                "event region must be a nonempty half-open integer rectangle"
            )

    def contains(self, position: Coordinate) -> bool:
        x, y = position
        return self.x_min <= x < self.x_max and self.y_min <= y < self.y_max


@dataclass(frozen=True, slots=True)
class MarketFactors:
    buy_price: Multiplier = Multiplier()
    sell_price: Multiplier = Multiplier()
    wage: Multiplier = Multiplier()
    jobs: Multiplier = Multiplier()

    def __post_init__(self) -> None:
        if any(
            type(factor) is not Multiplier
            for factor in (self.buy_price, self.sell_price, self.wage, self.jobs)
        ):
            raise ValueError("crisis factors must be event multipliers")


@dataclass(frozen=True, slots=True)
class ScheduledEvent:
    event_id: str
    kind: EventKind
    trigger: int
    duration: int
    regeneration: Multiplier | None = None
    region: Region | None = None
    market: MarketFactors | None = None

    def __post_init__(self) -> None:
        if type(self.event_id) is not str or _EVENT_ID.fullmatch(self.event_id) is None:
            raise ValueError("invalid event ID")
        if type(self.kind) is not EventKind:
            raise ValueError("invalid event kind")
        if type(self.trigger) is not int or self.trigger < 0:
            raise ValueError("event trigger must be a nonnegative integer")
        if (
            type(self.duration) is not int
            or not 1 <= self.duration <= MAX_EVENT_DURATION
        ):
            raise ValueError("event duration must be an integer between 1 and 10000")
        if self.kind is EventKind.LOCALIZED_SHORTAGE:
            if not isinstance(self.region, Region):
                raise ValueError("localized shortage requires a region")
        elif self.region is not None:
            raise ValueError("global events cannot have a region")
        if self.kind is EventKind.ECONOMIC_CRISIS:
            if self.regeneration is not None or (
                self.market is not None and not isinstance(self.market, MarketFactors)
            ):
                raise ValueError("economic crisis accepts only market factors")
            return
        if self.market is not None or not isinstance(self.regeneration, Multiplier):
            raise ValueError("resource events require a regeneration multiplier")
        factor = self.regeneration.value
        if self.kind is EventKind.RECOVERY:
            if factor < 1:
                raise ValueError("recovery multiplier must be at least 1")
        elif factor > 1:
            raise ValueError("shortage and scarcity multipliers must be at most 1")

    def active_at(self, tick: int) -> bool:
        return self.trigger <= tick < self.trigger + self.duration


def validate_schedule(
    events: tuple[ScheduledEvent, ...], world: WorldConfig, duration: int
) -> tuple[ScheduledEvent, ...]:
    """Validate the schedule against the scenario and order it by stable ID."""
    if type(events) is not tuple or len(events) > MAX_EVENTS:
        raise ValueError("event schedule must be a tuple of at most 32 events")
    ids: set[str] = set()
    for event in events:
        if not isinstance(event, ScheduledEvent):
            raise ValueError("event schedule must contain scheduled events")
        if event.event_id in ids:
            raise ValueError("event IDs must be unique")
        ids.add(event.event_id)
        if event.trigger >= duration:
            raise ValueError("event trigger must be within the run")
        region = event.region
        if region is not None and (
            region.x_max > world.width or region.y_max > world.height
        ):
            raise ValueError("event region must be within the grid")
    return tuple(sorted(events, key=lambda event: event.event_id))


@dataclass(frozen=True, slots=True)
class EventEffects:
    patch_rates: Mapping[Coordinate, int] | None = None
    market: MarketTerms = BASE_MARKET_TERMS
    patch_factors: Mapping[Coordinate, Fraction] | None = None


def compose_effects(
    active: tuple[ScheduledEvent, ...],
    patches: Iterable[Coordinate],
    *,
    fractional: bool = False,
) -> EventEffects:
    """Resolve the active set against baseline terms and existing patches."""
    global_factors = []
    local_factors = []
    market_factors = []
    for event in active:
        if event.regeneration is not None:
            if event.region is None:
                global_factors.append(event.regeneration.value)
            else:
                local_factors.append((event.region, event.regeneration.value))
        if event.market is not None:
            market_factors.append(event.market)

    rates: dict[Coordinate, int] = {}
    factors: dict[Coordinate, Fraction] = {}
    if global_factors or local_factors:
        global_factor = prod(global_factors, start=Fraction(1))
        for patch in patches:
            factor = prod(
                (local for region, local in local_factors if region.contains(patch)),
                start=global_factor,
            )
            if fractional:
                if factor != 1:
                    factors[patch] = factor
            else:
                rate = _scale(PATCH_REGENERATION, factor)
                if rate != PATCH_REGENERATION:
                    rates[patch] = rate

    sell = max(1, _scale(SELL_PRICE, prod(f.sell_price.value for f in market_factors)))
    return EventEffects(
        MappingProxyType(rates) if rates else None,
        MarketTerms(
            buy_price=max(
                sell, _scale(BUY_PRICE, prod(f.buy_price.value for f in market_factors))
            ),
            sell_price=sell,
            wage=max(1, _scale(WAGE, prod(f.wage.value for f in market_factors))),
            jobs=_scale(JOBS_PER_TICK, prod(f.jobs.value for f in market_factors)),
        ),
        MappingProxyType(factors) if factors else None,
    )


def _scale(base: int, factor: Fraction | int) -> int:
    return floor(base * min(factor, MAX_FACTOR))
