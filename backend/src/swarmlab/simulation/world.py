"""Seeded grid geometry and renewable food under versioned world rules."""

from collections.abc import Mapping
from copy import copy
from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType

from .randomness import MAX_ROOT_SEED, make_rng

type Coordinate = tuple[int, int]

WORLD_RULESET_VERSION = 1
SEASONAL_WORLD_RULESET_VERSION = 2
TRAVEL_WORLD_RULESET_VERSION = 3
DEFAULT_MOVEMENT_ENERGY_COST = 1
MAX_MOVEMENT_ENERGY_COST = 10
SEASON_TICKS = 25
LEAN_REGENERATION = Fraction(1, 2)
GROWING_REGENERATION = Fraction(3, 2)
MAX_REGENERATION = Fraction(4)
PATCH_INITIAL_FOOD = 5
PATCH_CAPACITY = 10
PATCH_REGENERATION = 1


def manhattan_distance(first: Coordinate, second: Coordinate) -> int:
    return abs(first[0] - second[0]) + abs(first[1] - second[1])


@dataclass(frozen=True, slots=True)
class WorldConfig:
    width: int = 20
    height: int = 20
    root_seed: int = 42
    ruleset: int = WORLD_RULESET_VERSION
    seasonal_regrowth: bool = False
    movement_energy_cost: int = DEFAULT_MOVEMENT_ENERGY_COST

    def __post_init__(self) -> None:
        for name, dimension in (("width", self.width), ("height", self.height)):
            if type(dimension) is not int or not 10 <= dimension <= 100:
                raise ValueError(f"{name} must be an integer between 10 and 100")
        if type(self.root_seed) is not int or not 0 <= self.root_seed <= MAX_ROOT_SEED:
            raise ValueError("root_seed must be an unsigned 64-bit integer")

        if type(self.ruleset) is not int or self.ruleset not in (
            WORLD_RULESET_VERSION,
            SEASONAL_WORLD_RULESET_VERSION,
            TRAVEL_WORLD_RULESET_VERSION,
        ):
            raise ValueError("unsupported world ruleset")
        if type(self.seasonal_regrowth) is not bool or (
            self.seasonal_regrowth and self.ruleset < SEASONAL_WORLD_RULESET_VERSION
        ):
            raise ValueError("seasonal regrowth requires world ruleset v2 or later")
        if type(self.movement_energy_cost) is not int or not (
            0 <= self.movement_energy_cost <= MAX_MOVEMENT_ENERGY_COST
        ):
            raise ValueError("movement energy cost must be an integer from 0 to 10")
        if (
            self.ruleset < TRAVEL_WORLD_RULESET_VERSION
            and self.movement_energy_cost != DEFAULT_MOVEMENT_ENERGY_COST
        ):
            raise ValueError("configurable movement energy requires world ruleset v3")

    @property
    def market_position(self) -> Coordinate:
        return self.width // 2, self.height // 2

    def regrowth_rate(self, position: Coordinate, tick: int) -> Fraction:
        if not self.seasonal_regrowth:
            return Fraction(PATCH_REGENERATION)
        east = position[0] >= self.width // 2
        west_growing = (tick // SEASON_TICKS) % 2 == 0
        return LEAN_REGENERATION if east == west_growing else GROWING_REGENERATION

    def contains(self, position: Coordinate) -> bool:
        x, y = position
        return (
            type(x) is int
            and type(y) is int
            and 0 <= x < self.width
            and 0 <= y < self.height
        )


@dataclass(frozen=True, slots=True)
class WorldView:
    config: WorldConfig
    patches: Mapping[Coordinate, int]


class World:
    def __init__(self, config: WorldConfig) -> None:
        self._config = config
        market = config.market_position
        candidates = [
            (x, y)
            for y in range(config.height)
            for x in range(config.width)
            if (x, y) != market
        ]
        patch_count = max(1, len(candidates) // 5)
        rng = make_rng(config.root_seed, "world.food-patches")
        locations = rng.sample(candidates, patch_count)
        self._food_by_patch = dict.fromkeys(
            sorted(locations, key=lambda position: (position[1], position[0])),
            PATCH_INITIAL_FOOD,
        )
        self._regrowth_remainder: dict[Coordinate, Fraction] = {}

    @property
    def config(self) -> WorldConfig:
        return self._config

    @property
    def patches(self) -> Mapping[Coordinate, int]:
        """Return a read-only view of current patch stocks in row-major order."""
        return MappingProxyType(self._food_by_patch)

    def food_at(self, position: Coordinate) -> int:
        """Return patch food at an in-bounds position, or zero at a non-patch cell."""
        if not self._config.contains(position):
            raise ValueError(f"position {position!r} lies outside the grid")
        return self._food_by_patch.get(position, 0)

    def copy(self) -> World:
        """Copy current stocks for a staged simulation tick."""
        world = copy(self)
        world._food_by_patch = self._food_by_patch.copy()
        world._regrowth_remainder = self._regrowth_remainder.copy()
        return world

    def harvest_food(self, position: Coordinate) -> None:
        """Remove one unit from a stocked patch."""
        stock = self.food_at(position)
        if stock == 0:
            raise ValueError(f"no patch food at {position!r}")
        self._food_by_patch[position] = stock - 1

    def regenerate_food(self, rates: Mapping[Coordinate, int] | None = None) -> int:
        """Apply one tick of regeneration and return the food produced."""
        if rates is not None and any(
            position not in self._food_by_patch or type(rate) is not int or rate < 0
            for position, rate in rates.items()
        ):
            raise ValueError(
                "regeneration rates require existing patches and nonnegative integers"
            )
        produced = 0
        for position, stock in self._food_by_patch.items():
            rate = (
                PATCH_REGENERATION
                if rates is None
                else rates.get(position, PATCH_REGENERATION)
            )
            new_stock = min(PATCH_CAPACITY, stock + rate)
            self._food_by_patch[position] = new_stock
            produced += new_stock - stock
        return produced

    def regenerate_food_v2(
        self, tick: int, factors: Mapping[Coordinate, Fraction] | None = None
    ) -> int:
        """Accumulate fractional production while a patch has room to grow."""
        produced = 0
        for position, stock in self._food_by_patch.items():
            factor = factors.get(position, Fraction(1)) if factors else Fraction(1)
            rate = min(
                MAX_REGENERATION, self._config.regrowth_rate(position, tick) * factor
            )
            credit = self._regrowth_remainder.get(position, Fraction(0)) + rate
            whole = int(credit)
            new_stock = min(PATCH_CAPACITY, stock + whole)
            if new_stock < PATCH_CAPACITY and credit != whole:
                self._regrowth_remainder[position] = credit - whole
            else:
                self._regrowth_remainder.pop(position, None)
            self._food_by_patch[position] = new_stock
            produced += new_stock - stock
        return produced
