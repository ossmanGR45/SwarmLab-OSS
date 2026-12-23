"""Seeded grid geometry and renewable food under world ruleset v1."""

from collections.abc import Mapping
from copy import copy
from dataclasses import dataclass
from types import MappingProxyType

from .randomness import MAX_ROOT_SEED, make_rng

type Coordinate = tuple[int, int]

WORLD_RULESET_VERSION = 1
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

    def __post_init__(self) -> None:
        for name, dimension in (("width", self.width), ("height", self.height)):
            if type(dimension) is not int or not 10 <= dimension <= 100:
                raise ValueError(f"{name} must be an integer between 10 and 100")
        if type(self.root_seed) is not int or not 0 <= self.root_seed <= MAX_ROOT_SEED:
            raise ValueError("root_seed must be an unsigned 64-bit integer")

    @property
    def market_position(self) -> Coordinate:
        return self.width // 2, self.height // 2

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
