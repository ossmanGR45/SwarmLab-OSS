import pytest

from swarmlab.simulation.randomness import make_rng
from swarmlab.simulation.world import World, WorldConfig


def test_rng_v1_patch_fixture() -> None:
    world = World(WorldConfig(width=10, height=10))

    assert world.config.root_seed == 42
    assert tuple(world.patches.items()) == (
        ((1, 0), 5),
        ((5, 0), 5),
        ((7, 1), 5),
        ((0, 2), 5),
        ((2, 2), 5),
        ((6, 3), 5),
        ((0, 4), 5),
        ((6, 4), 5),
        ((1, 5), 5),
        ((6, 5), 5),
        ((5, 6), 5),
        ((6, 6), 5),
        ((1, 7), 5),
        ((3, 7), 5),
        ((4, 7), 5),
        ((1, 8), 5),
        ((5, 8), 5),
        ((8, 8), 5),
        ((6, 9), 5),
    )


def test_world_initialization_is_independent_of_other_draws_and_worlds() -> None:
    config = WorldConfig()
    first = World(config)
    other_stream = make_rng(config.root_seed, "test.other-stream")
    patch_stream = make_rng(config.root_seed, "world.food-patches")
    assert other_stream.getstate() != patch_stream.getstate()
    other_stream.getrandbits(1024)
    first.regenerate_food()

    second = World(config)
    assert tuple(first.patches) == tuple(second.patches)
    assert set(first.patches.values()) == {6}
    assert set(second.patches.values()) == {5}
    assert len(second.patches) == 79
    assert second.patches.keys() != World(WorldConfig(root_seed=43)).patches.keys()


@pytest.mark.parametrize(
    ("width", "height", "root_seed"),
    [(10, 10, 0), (11, 14, 42), (100, 100, (1 << 64) - 1)],
)
def test_patch_regeneration_respects_bounds_and_capacity(
    width: int, height: int, root_seed: int
) -> None:
    config = WorldConfig(width, height, root_seed)
    world = World(config)
    patch_positions = set(world.patches)
    assert config.market_position == (width // 2, height // 2)
    assert config.market_position not in patch_positions
    assert len(patch_positions) == (width * height - 1) // 5
    assert all(config.contains(position) for position in patch_positions)

    for tick in range(9):
        for y in range(height):
            for x in range(width):
                position = (x, y)
                expected = min(5 + tick, 10) if position in patch_positions else 0
                assert world.food_at(position) == expected
        assert world.regenerate_food() == (len(patch_positions) if tick < 5 else 0)
        assert world.patches.keys() == patch_positions


@pytest.mark.parametrize("position", [(-1, 0), (0, -1), (11, 0), (0, 14)])
def test_grid_edges_do_not_wrap(position: tuple[int, int]) -> None:
    config = WorldConfig(width=11, height=14)
    world = World(config)

    assert config.contains((0, 0))
    assert config.contains((10, 13))
    assert not config.contains(position)
    with pytest.raises(ValueError, match="outside the grid"):
        world.food_at(position)


@pytest.mark.parametrize(
    ("field", "invalid"),
    [
        ("width", 9),
        ("width", 101),
        ("height", 9),
        ("height", 101),
        ("height", 20.0),
        ("root_seed", -1),
        ("root_seed", 1 << 64),
        ("root_seed", True),
    ],
)
def test_invalid_world_configuration_is_rejected(field: str, invalid: object) -> None:
    with pytest.raises(ValueError, match=field):
        WorldConfig(**{field: invalid})
