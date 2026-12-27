"""Compare committed DecisionTrace v1 evidence in tick and stable agent order."""

import json
from typing import Literal

from swarmlab.experiment import PolicyKind
from swarmlab.storage.repository import Repository
from swarmlab.storage.traces import TracePlan

from .boundary import ApiProblem
from .comparison import _BUILD_KEYS, _capture
from .models import DecisionView, InputModel, ObjectID, OutputModel, TraceInput, Version


class Choice(InputModel):
    policy: PolicyKind
    checkpoint_id: ObjectID | None = None


class HeadToHead(InputModel):
    reference: Choice
    candidate: Choice
    trace: TraceInput


class Pair(InputModel):
    reference: ObjectID
    candidate: ObjectID


class Difference(OutputModel):
    tick: int
    agent: int
    kinds: list[Literal["observation", "decision", "execution", "outcome"]]


class DecisionComparison(OutputModel):
    schema_version: Version = 1
    mismatches: list[str]
    compared: int = 0
    complete: bool = False
    verified_first: bool = False
    differences: list[Difference]
    shared_ticks: list[int]


def launch(repo: Repository, experiment_id: str, request: HeadToHead) -> Pair:
    plan = request.trace
    a, b = request.reference, request.candidate
    runs = repo.enqueue_pair(
        experiment_id,
        ((a.policy, a.checkpoint_id), (b.policy, b.checkpoint_id)),
        TracePlan(tuple(plan.agents), plan.start, plan.end, plan.stride),
    )
    return Pair(reference=runs[0].id, candidate=runs[1].id)


def observation(d: DecisionView) -> tuple[object, ...]:
    return (
        d.energy,
        d.food,
        d.money,
        d.position,
        d.age,
        d.food_capacity,
        d.action_count,
        d.cumulative_reward,
        d.food_here,
        d.market_position,
        d.market_in_range,
        d.market,
        d.adjacent_food,
        [name for name, _ in d.legal],
        d.blocked,
    )


def difference(tick: int, agent: int, a: DecisionView, b: DecisionView) -> Difference:
    result = Difference(tick=tick, agent=agent, kinds=[])
    if observation(a) != observation(b):
        result.kinds.append("observation")
    if a.intended != b.intended:
        result.kinds.append("decision")
    if (a.executed, a.conflict) != (b.executed, b.conflict):
        result.kinds.append("execution")
    if (a.reward, a.rewards, a.after) != (b.reward, b.rewards, b.after):
        result.kinds.append("outcome")
    return result


def decode(page: dict[str, object]) -> dict[int, DecisionView]:
    batch = page.get("decisions")
    if not isinstance(batch, dict):
        return {}
    return {int(i): DecisionView.model_validate(value) for i, value in batch.items()}


def compare_decisions(repo: Repository, pair: Pair) -> DecisionComparison:
    if pair.reference == pair.candidate:
        raise ApiProblem(422, "duplicate_run", "Choose two different runs.")
    a, b = (_capture(repo, key) for key in (pair.reference, pair.candidate))
    left, right = a.run, b.run
    if not left.status.terminal or not right.status.terminal:
        raise ApiProblem(409, "active_pair", "Wait for both runs to finish.")
    issues = []
    if left.seed != right.seed:
        issues.append("seed")
    x, y = json.loads(a.scenario), json.loads(b.scenario)
    issues.extend(key for key in x if x[key] != y[key])
    issues.extend(
        key
        for key in _BUILD_KEYS
        if left.provenance.get(key) != right.provenance.get(key)
    )
    result = DecisionComparison(mismatches=issues, differences=[], shared_ticks=[])
    alive = [set(range(run.population)) for run in (left, right)]
    prefix = not issues
    covered = True
    found = False
    with repo.paired_traces(left.id, right.id) as read:
        ends = [r.last_committed_tick for r in (left, right)]
        end = min(v if v is not None else -1 for v in ends)
        for tick in range(end + 1):
            pages = read(tick)
            if any(p.get("lastTick") is None for p in pages):
                break
            first, second = map(decode, pages)
            # A missing live agent on either side breaks proof permanently.
            covered = covered and first.keys() == alive[0] and second.keys() == alive[1]
            prefix = prefix and covered and alive[0] == alive[1]
            common = first.keys() & second.keys()
            if common:
                result.shared_ticks.append(tick)
            for agent in sorted(common):
                result.compared += 1
                event = difference(tick, agent, first[agent], second[agent])
                if event.kinds:
                    result.differences.append(event)
                if not found and "decision" in event.kinds:
                    result.verified_first = prefix
                    found = True
            for living, batch in zip(alive, (first, second), strict=True):
                living.difference_update(
                    i for i, d in batch.items() if not d.after.alive
                )
        result.complete = (
            covered
            and all(r.status.value == "completed" for r in (left, right))
            and end >= 0
            and ends[0] == ends[1]
            and len(result.shared_ticks) == end + 1
        )
    return result
