"""Deterministic snapshot records shared by the headless workflows."""

import json
from dataclasses import asdict
from hashlib import sha256

from .scheduler import Snapshot


def state_record(snapshot: Snapshot) -> dict[str, object]:
    market = snapshot.market
    assert market is not None
    return {
        "market": asdict(market),
        "patches": [
            {"x": x, "y": y, "food": food}
            for (x, y), food in snapshot.world.patches.items()
        ],
        "agents": [
            {**asdict(agent), "alive": agent.alive} for agent in snapshot.agents
        ],
    }


def canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def state_digest(snapshot: Snapshot) -> str:
    return sha256(canonical_json(state_record(snapshot)).encode("ascii")).hexdigest()
