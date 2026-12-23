"""Independent dense Q-tables with masked decisions and updates."""

from array import array
from bisect import bisect_left
from dataclasses import dataclass, replace
from math import fsum, isfinite
from random import Random
from sys import byteorder

from .agents import Action
from .policy import ActionMask, Observation, PolicyState, PolicyValue, Transition
from .randomness import MAX_ROOT_SEED, make_rng
from .rewards import REWARD_VERSION
from .world import manhattan_distance

Q_LEARNING_VERSION = 1
Q_ENCODING_VERSION = 1
Q_STATE_COUNT = 216
Q_TABLE_SHAPE = Q_STATE_COUNT, len(Action)
Q_TABLE_BYTES = Q_STATE_COUNT * len(Action) * 4

_ACTIONS = tuple(Action)
_ACTION_IDS = tuple(action.value for action in _ACTIONS)
_ACTION_COLUMNS = {action: index for index, action in enumerate(_ACTIONS)}
_TABLE_SIZE = Q_STATE_COUNT * len(_ACTIONS)
_FLOAT32_MAX = float.fromhex("0x1.fffffep127")


def encode_observation(observation: Observation) -> int:
    """Map a living agent's observation to its row in encoding v1."""
    agent = observation.agent
    if not agent.alive:
        raise ValueError("Q encoding requires a living agent")
    energy = bisect_left((25, 50, 75), agent.energy)
    food = bisect_left((0, 2), agent.food)
    nearby_stock = observation.food_here + sum(
        cell.food for cell in observation.neighbors
    )
    nearby = bisect_left((0, 4), nearby_stock)
    money = bisect_left((2, 9), agent.money)
    market_in_range = (
        observation.market is not None
        and manhattan_distance(agent.position, observation.market_position) <= 1
    )
    return ((((energy * 3 + food) * 3 + nearby) * 3 + money) * 2) + int(
        not market_in_range
    )


@dataclass(frozen=True, slots=True)
class QLearningConfig:
    alpha: float = 0.1
    gamma: float = 0.95
    epsilon: float = 1.0

    def __post_init__(self) -> None:
        if type(self.alpha) not in (int, float) or not 0 < self.alpha <= 1:
            raise ValueError("alpha must be a number in (0, 1]")
        if type(self.gamma) not in (int, float) or not 0 <= self.gamma <= 1:
            raise ValueError("gamma must be a number in [0, 1]")
        if type(self.epsilon) not in (int, float) or not 0 <= self.epsilon <= 1:
            raise ValueError("epsilon must be a number in [0, 1]")


class QLearningPolicy:
    def __init__(
        self,
        agent_count: int,
        config: QLearningConfig = QLearningConfig(),
        *,
        frozen: bool = False,
    ) -> None:
        if type(agent_count) is not int or not 1 <= agent_count <= 500:
            raise ValueError("agent_count must be an integer between 1 and 500")
        self._tables = tuple(
            array("f", [0.0]) * _TABLE_SIZE for _ in range(agent_count)
        )
        self._config = config
        self._frozen = frozen
        self._seed = 0
        self._streams: dict[int, Random] = {}

    def reset(self, seed: int) -> None:
        if type(seed) is not int or not 0 <= seed <= MAX_ROOT_SEED:
            raise ValueError("policy seed must be an unsigned 64-bit integer")
        self._seed = seed
        self._streams.clear()

    def set_epsilon(self, epsilon: float) -> None:
        """Set exploration for the next training decisions and retain learned tables."""
        self._config = replace(self._config, epsilon=epsilon)

    def q_value(self, agent_id: int, state: int, action: Action) -> float:
        if type(state) is not int or not 0 <= state < Q_STATE_COUNT:
            raise ValueError("state row is outside the Q table")
        return self._table(agent_id)[state * len(_ACTIONS) + _ACTION_COLUMNS[action]]

    def act(self, observation: Observation, legal_actions: ActionMask) -> Action:
        _validate_mask(legal_actions)
        agent_id = observation.agent.id
        table = self._table(agent_id)
        row = encode_observation(observation) * len(_ACTIONS)
        if not self._frozen and self._config.epsilon > 0:
            rng = self._streams.get(agent_id)
            if rng is None:
                namespace = f"policy/q-learning/v{Q_LEARNING_VERSION}/agent/{agent_id}"
                rng = self._streams[agent_id] = make_rng(self._seed, namespace)
            if rng.random() < self._config.epsilon:
                return rng.choice(legal_actions)
        return max(
            legal_actions,
            key=lambda action: (
                table[row + _ACTION_COLUMNS[action]],
                -_ACTION_COLUMNS[action],
            ),
        )

    def learn(self, transition: Transition) -> None:
        if self._frozen:
            return
        _validate_mask(transition.legal_actions)
        if (
            not isinstance(transition.intended, Action)
            or transition.intended not in transition.legal_actions
        ):
            raise ValueError("intended action is outside the previous legal mask")
        observation = transition.observation
        agent_id = observation.agent.id
        table = self._table(agent_id)
        row = encode_observation(observation) * len(_ACTIONS)
        index = row + _ACTION_COLUMNS[transition.intended]
        target = fsum(component.value for component in transition.reward_components)
        if transition.terminal_reason is None:
            following = transition.next_observation
            if following is None or following.agent.id != agent_id:
                raise ValueError(
                    "nonterminal transition requires the same agent's next observation"
                )
            _validate_mask(transition.next_legal_actions)
            next_row = encode_observation(following) * len(_ACTIONS)
            best = max(
                table[next_row + _ACTION_COLUMNS[action]]
                for action in transition.next_legal_actions
            )
            target += self._config.gamma * best
        alpha = self._config.alpha
        updated = (1 - alpha) * table[index] + alpha * target
        table[index] = _float32_value(updated)

    def export_state(self) -> PolicyState:
        return {
            "algorithm_version": Q_LEARNING_VERSION,
            "encoding_version": Q_ENCODING_VERSION,
            "reward_version": REWARD_VERSION,
            "action_ids": _ACTION_IDS,
            "tables": tuple(tuple(table) for table in self._tables),
        }

    def import_state(self, state: PolicyState) -> None:
        for key, version in (
            ("algorithm_version", Q_LEARNING_VERSION),
            ("encoding_version", Q_ENCODING_VERSION),
            ("reward_version", REWARD_VERSION),
        ):
            value = state.get(key)
            if type(value) is not int or value != version:
                raise ValueError(f"incompatible {key}")
        if state.get("action_ids") != _ACTION_IDS:
            raise ValueError("incompatible action_ids")
        tables = state.get("tables")
        if not isinstance(tables, tuple) or len(tables) != len(self._tables):
            raise ValueError("learned state must contain one table per agent ID")
        self._tables = tuple(_decode_table(table) for table in tables)

    def export_table_bytes(self) -> bytes:
        """Return row-major little-endian float32 bytes in stable agent ID order."""
        if byteorder == "little":
            return b"".join(table.tobytes() for table in self._tables)
        parts = []
        for table in self._tables:
            little_endian = table[:]
            little_endian.byteswap()
            parts.append(little_endian.tobytes())
        return b"".join(parts)

    def import_table_bytes(self, payload: bytes) -> None:
        """Install compatible checkpoint bytes after checking the complete payload."""
        values = decode_table_bytes(payload, len(self._tables))
        self._tables = tuple(
            values[offset : offset + _TABLE_SIZE]
            for offset in range(0, len(values), _TABLE_SIZE)
        )

    def _table(self, agent_id: int) -> array[float]:
        if type(agent_id) is not int or not 0 <= agent_id < len(self._tables):
            raise ValueError("agent ID is outside the Q table population")
        return self._tables[agent_id]


def _validate_mask(legal_actions: ActionMask) -> None:
    if not legal_actions or any(
        not isinstance(action, Action) for action in legal_actions
    ):
        raise ValueError("a legal action mask must contain at least one valid action")


def _float32_value(value: PolicyValue) -> float:
    if (
        type(value) is not float and type(value) is not int
    ) or not -_FLOAT32_MAX <= value <= _FLOAT32_MAX:
        raise ValueError("Q value must be a finite float32 number")
    return float(value)


def _decode_table(table: PolicyValue) -> array[float]:
    if not isinstance(table, tuple) or len(table) != _TABLE_SIZE:
        raise ValueError("incompatible Q table shape")
    return array("f", (_float32_value(value) for value in table))


def decode_table_bytes(payload: bytes, population: int) -> array[float]:
    """Validate checkpoint bytes and decode the flat array in native byte order."""
    if type(payload) is not bytes or len(payload) != population * Q_TABLE_BYTES:
        raise ValueError("incompatible Q payload length")
    values = array("f")
    values.frombytes(payload)
    if byteorder == "big":
        values.byteswap()
    if not all(map(isfinite, values)):
        raise ValueError("Q payload must contain only finite float32 values")
    return values
