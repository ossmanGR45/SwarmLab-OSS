"""Reconstruct one SL-020 episode offline and check it against the original recording."""

import argparse
import gzip
import json
from hashlib import sha256
from math import fsum
from pathlib import Path

from pydantic.alias_generators import to_camel
from swarmlab.api.models import ConfigInput
from swarmlab.simulation.agents import Action
from swarmlab.simulation.checkpoints import load_checkpoint
from swarmlab.simulation.episode import PolicyEpisode
from swarmlab.simulation.policy import ActionMask, Observation
from swarmlab.simulation.q_learning import (
    Q_ENCODING_VERSION,
    Q_LEARNING_VERSION,
    QLearningPolicy,
    encode_observation,
)
from swarmlab.simulation.reporting import canonical_json, state_digest, state_record
from swarmlab.simulation.rewards import QLearningReward
from swarmlab.simulation.scheduler import Simulation
from swarmlab.simulation.world import manhattan_distance

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "research/evaluation-v1"
OUTPUT = ROOT / "frontend/src/decisionReplay.json"
SEED = "11557885522336586308"
ARCHIVE = "6aa5cf28af4d4c485479090d5b6c315a28ed2b2cd363c03b2c3425ab019933b5"


class RecordingPolicy(QLearningPolicy):
    """Observe the real frozen selector before resolution. Never call it twice."""

    def act(self, observation: Observation, legal_actions: ActionMask) -> Action:
        agent = observation.agent
        row = encode_observation(observation)
        self.choices[agent.id] = {
            "row": row,
            "position": agent.position,
            "energy": agent.energy,
            "food": agent.food,
            "money": agent.money,
            "marketInRange": observation.market is not None
            and manhattan_distance(agent.position, observation.market_position) <= 1,
            "foodHere": observation.food_here,
            "adjacentFood": {c.action: c.food for c in observation.neighbors},
            "legal": [
                [action, self.q_value(agent.id, row, action)]
                for action in legal_actions
            ],
        }
        return super().act(observation, legal_actions)

    choices: dict[int, dict]


def reference() -> dict:
    archive = STUDY / "raw.jsonl.gz"
    if sha256(archive.read_bytes()).hexdigest() != ARCHIVE:
        raise ValueError("Unexpected SL-020 archive")
    with gzip.open(archive) as data:
        next(data)
        for line in data:
            case = json.loads(line)
            if (case["scenario"], case["condition"], case["seed"]) == (
                "scarcity",
                "frozen",
                SEED,
            ):
                return case
    raise ValueError("Missing SL-020 reference")


def replay() -> dict:
    case = reference()
    config = ConfigInput.model_validate(case["configuration"]).domain()
    checkpoint = load_checkpoint(STUDY / "checkpoint.json")
    if checkpoint.table_sha256 != case["table_sha256"]:
        raise ValueError("Study table mismatch")
    policy = RecordingPolicy(config.agents.population, frozen=True)
    policy.import_table_bytes(checkpoint.table_bytes)
    simulation = Simulation.with_market(
        config.world, config.agents, events=config.events
    )
    if state_digest(simulation.snapshot()) != case["initial_state_sha256"]:
        raise ValueError("Starting state mismatch")
    episode = PolicyEpisode(
        simulation,
        policy,
        seed=int(SEED),
        measure_rewards=True,
        reward=QLearningReward(config.agents.energy_cap),
    )
    frames = []
    digest = sha256()
    while simulation.stop_reason is None:
        policy.choices = {}
        tick = episode.step()
        actions = [(a.agent_id, a.intended, a.executed) for a in tick.outcomes]
        digest.update((canonical_json(actions) + "\n").encode("ascii"))
        rewards = dict(episode.last_agent_rewards or ())
        # The map depicts committed state. Decisions retain the pre-action observation.
        state = state_record(tick.snapshot)
        state["agents"] = [
            {to_camel(k): v for k, v in agent.items()} for agent in state["agents"]
        ]
        alive = sum(agent.alive for agent in tick.snapshot.agents)
        if alive != case["metrics"][tick.tick]["survival"]["numerator"]:
            raise ValueError(f"Survival mismatch at tick {tick.tick}")
        for action in tick.outcomes:
            policy.choices[action.agent_id].update(
                intended=action.intended,
                executed=action.executed,
                conflict=action.conflict_reason,
                rewards={r.name: r.value for r in rewards[action.agent_id]},
            )
        frames.append(
            {
                "decisions": policy.choices,
                "snapshot": {
                    "schemaVersion": 1,
                    "tick": tick.tick,
                    "completedTicks": tick.snapshot.tick,
                    "state": state,
                    "agentActions": [
                        {
                            "agentId": i,
                            "action": executed,
                            "reward": fsum(r.value for r in rewards[i]),
                        }
                        for i, _, executed in actions
                    ],
                },
            }
        )
    if (
        digest.hexdigest() != case["actions_sha256"]
        or state_digest(simulation.snapshot()) != case["final_state_sha256"]
        or len(frames) != len(case["metrics"])
        or policy.export_table_bytes() != checkpoint.table_bytes
    ):
        raise ValueError("Replay failed the SL-020 identity checks")
    # The narrative and shortcuts are specific to this episode.
    if frames[33]["decisions"][6]["executed"] != "harvest":
        raise ValueError("Missing Agent 6 harvest")
    for tick_index in range(34, 53):
        choice = frames[tick_index]["decisions"][6]
        if (
            choice["row"] != 35
            or choice["executed"] != "rest"
            or choice["food"] != 1
            or choice["energy"] != 53 - tick_index
            or Action.EAT not in dict(choice["legal"])
        ):
            raise ValueError(f"Unexpected Agent 6 decision at tick {tick_index}")
    return {
        "version": 1,
        "config": case["configuration"],
        "encoder": Q_ENCODING_VERSION,
        "algorithm": Q_LEARNING_VERSION,
        "table": checkpoint.table_sha256,
        "actions": digest.hexdigest(),
        "initial": case["initial_state_sha256"],
        "final": case["final_state_sha256"],
        "frames": frames,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write", action="store_true", help="Regenerate the bundled example"
    )
    args = parser.parse_args()
    recording = replay()
    frames = recording.pop("frames")
    # One line per tick keeps diffs local and avoids a dependency on a backend server.
    content = canonical_json(recording)[:-1] + ',"frames":[\n'
    content += ",\n".join(map(canonical_json, frames)) + "\n]}\n"
    if len(content) > 1024 * 1024:
        raise ValueError("Example exceeds 1 MiB")
    if args.write:
        OUTPUT.write_text(content, encoding="ascii", newline="\n")
    elif OUTPUT.read_text(encoding="ascii") != content:
        raise ValueError("Bundled decision replay differs from verified reconstruction")
    print(f"Verified {len(frames)} ticks, seed {SEED}, {len(content)} bytes")


if __name__ == "__main__":
    main()
