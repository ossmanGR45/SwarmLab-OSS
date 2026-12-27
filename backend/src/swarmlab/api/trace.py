"""Encode one worker tick without asking the policy to act again."""

from math import fsum

from pydantic_core import to_json

from swarmlab.simulation.baselines import HeuristicPolicy, heuristic_choice
from swarmlab.simulation.episode import PolicyEpisode
from swarmlab.simulation.policy import Policy
from swarmlab.simulation.q_learning import QLearningPolicy, encode_observation
from swarmlab.simulation.scheduler import Blocked, TickResult
from swarmlab.simulation.world import manhattan_distance
from swarmlab.storage.traces import Frame


def frame(
    episode: PolicyEpisode,
    policy: Policy,
    result: TickResult,
    blocked: Blocked,
    remaining: int,
) -> Frame:
    rewards = dict(episode.last_agent_rewards or ())
    decisions: dict[int, dict[str, object]] = {}
    for outcome in result.outcomes:
        i = outcome.agent_id
        if i not in episode.inputs:
            continue
        obs, mask = episode.inputs[i]
        before = obs.agent
        after = result.snapshot.agents[i]
        row = None
        rule = None
        values: dict[str, float] = {}
        if isinstance(policy, QLearningPolicy):
            # Only frozen tables can be traced, so values are stable after resolution.
            row = encode_observation(obs)
            values = {a: policy.q_value(i, row, a) for a in mask}
        elif isinstance(policy, HeuristicPolicy):
            _, rule = heuristic_choice(obs, mask)
        decisions[i] = {
            "energy": before.energy,
            "food": before.food,
            "money": before.money,
            "position": before.position,
            "age": before.age,
            "foodCapacity": before.food_capacity,
            "actionCount": before.action_count,
            "policyType": before.policy_type,
            "cumulativeReward": before.cumulative_reward,
            "foodHere": obs.food_here,
            "marketPosition": obs.market_position,
            "marketInRange": obs.market is not None
            and manhattan_distance(before.position, obs.market_position) <= 1,
            "market": {
                "food": obs.market.food,
                "treasury": obs.market.treasury,
                "jobs": obs.market.jobs,
            }
            if obs.market
            else None,
            "adjacentFood": {n.action: n.food for n in obs.neighbors},
            "row": row,
            "rule": rule,
            "legal": [(a, values.get(a)) for a in mask],
            "blocked": blocked[i],
            "intended": outcome.intended,
            "executed": outcome.executed,
            "conflict": outcome.conflict_reason,
            "rewards": {r.name: r.value for r in rewards[i]},
            "reward": fsum(r.value for r in rewards[i]),
            "after": {
                "energy": after.energy,
                "food": after.food,
                "money": after.money,
                "position": after.position,
                "alive": after.alive,
            },
        }
    return Frame.encode(to_json(decisions), tuple(decisions), remaining)
