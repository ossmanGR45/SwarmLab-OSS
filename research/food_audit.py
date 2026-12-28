"""SL-038 development diagnostics. Run from the project root with the backend installed."""

import argparse
import gzip
import json
import platform
import subprocess
from collections import Counter
from dataclasses import asdict, replace
from hashlib import sha256
from pathlib import Path
from random import Random
from statistics import mean
from time import perf_counter, process_time

from run_evaluation import (
    FREEZE,
    LOCKFILE,
    VERSIONS,
    read_json,
    study_plan,
    text_digest,
)
from run_pilot import host_hardware
from swarmlab.simulation.agents import Action
from swarmlab.simulation.baselines import HeuristicPolicy, RandomPolicy
from swarmlab.simulation.checkpoints import TrainingPlan
from swarmlab.simulation.episode import PolicyEpisode
from swarmlab.simulation.ledger import Account, AccountKind, Commodity, LedgerEntry
from swarmlab.simulation.policy import Policy, Transition
from swarmlab.simulation.q_learning import QLearningPolicy, encode_observation
from swarmlab.simulation.reporting import canonical_json, state_digest
from swarmlab.simulation.rewards import QLearningReward
from swarmlab.simulation.scheduler import Simulation, StopReason, TickResult
from swarmlab.simulation.world import WorldConfig

ROOTS = range(38001, 38011)
FOOD = (Action.HARVEST, Action.EAT)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


class TrackedLearner(QLearningPolicy):
    """Join delayed callbacks to their original decisions within one episode."""

    def reset(self, seed: int) -> None:
        super().reset(seed)
        self.updates: dict[tuple[int, int], dict] = {}

    def learn(self, transition: Transition) -> None:
        obs = transition.observation
        key = obs.tick, obs.agent.id
        require(key not in self.updates, "duplicate update")
        super().learn(transition)
        self.updates[key] = {
            "action": transition.intended,
            "terminal": transition.terminal_reason,
            "value": self.q_value(
                obs.agent.id, encode_observation(obs), transition.intended
            ),
        }


def reconcile(result: TickResult) -> None:
    expected = []
    for outcome in result.outcomes:
        action = outcome.executed
        agent = Account(AccountKind.AGENT, outcome.agent_id)
        if outcome.conflict_reason is not None:
            require(action is Action.WAIT, "conflict without wait")
        else:
            require(action == outcome.intended, "unexplained substitution")
        if action is Action.HARVEST:
            position = result.snapshot.agents[outcome.agent_id].position
            source, dest = Account(AccountKind.PATCH, position), agent
        elif action is Action.EAT:
            source, dest = agent, Account(AccountKind.CONSUMPTION)
        else:
            continue
        expected.append(
            LedgerEntry(result.tick, action, Commodity.FOOD, 1, source, dest)
        )
    actual = [e for e in result.ledger if e.reason in FOOD]
    require(
        Counter(expected) == Counter(actual), f"food ledger mismatch at {result.tick}"
    )


def decisions(episode: PolicyEpisode, result: TickResult) -> list[dict]:
    reconcile(result)
    rewards = dict(episode.last_agent_rewards or ())
    records = []
    for outcome in result.outcomes:
        i = outcome.agent_id
        obs, legal = episode.inputs[i]
        after = result.snapshot.agents[i]
        require(outcome.intended in legal, "illegal intention")
        terminal = (
            "death"
            if not after.alive
            else ("time_limit" if result.stop_reason is StopReason.TIME_LIMIT else None)
        )
        records.append(
            dict(
                tick=result.tick,
                **asdict(outcome),
                row=encode_observation(obs),
                legal=legal,
                here=obs.food_here,
                food=obs.agent.food,
                energy=obs.agent.energy,
                after=after.energy,
                terminal=terminal,
                rewards={r.name: r.value for r in rewards[i]},
            )
        )
    return records


def rates(records: list[dict], action: Action) -> dict:
    legal = [r for r in records if action in r["legal"]]
    choices = [r for r in legal if r["intended"] == action]
    executed = [r for r in records if r["executed"] == action]
    conflicts = sum(r["conflict_reason"] is not None for r in choices)
    require(len(choices) == len(executed) + conflicts, "choice mismatch")
    return {
        "legal": len(legal),
        "choices": len(choices),
        "conflicts": conflicts,
        "executions": len(executed),
        "units": len(executed),
        "access": len({r["agent_id"] for r in legal}),
        "users": len({r["agent_id"] for r in executed}),
        "choice_rate": len(choices) / len(legal) if legal else None,
        "choice_reason": None if legal else "no opportunities",
        "execution_rate": len(executed) / len(choices) if choices else None,
        "execution_reason": None if choices else "no choices",
    }


def run(
    plan: TrainingPlan, seed: int, policy: Policy, training: bool, capture: bool
) -> tuple[dict, list[dict]]:
    started = perf_counter()
    sim = Simulation.with_market(
        WorldConfig(plan.width, plan.height, seed), plan.agents
    )
    initial = state_digest(sim.snapshot())
    episode = PolicyEpisode(
        sim,
        policy,
        seed=seed,
        learning=training,
        reward=QLearningReward(plan.agents.energy_cap) if training or capture else None,
        measure_rewards=capture,
    )
    records = []
    actions = sha256()
    living = []
    while sim.stop_reason is None:
        result = episode.step(
            capture={i: {} for i in range(plan.agents.population)} if capture else None
        )
        actions.update(canonical_json([asdict(o) for o in result.outcomes]).encode())
        living.append(sum(a.alive for a in result.snapshot.agents))
        if capture:
            records.extend(decisions(episode, result))
    if isinstance(policy, TrackedLearner):
        for r in records:
            update = policy.updates.pop((r["tick"], r["agent_id"]))
            require(
                (update["action"], update["terminal"])
                == (r["intended"], r["terminal"]),
                "transition mismatch",
            )
            r["updated_value"] = update["value"]
        require(not policy.updates, "unmatched updates")
    return {
        "initial": initial,
        "final": state_digest(sim.snapshot()),
        "actions": actions.hexdigest(),
        "living": living,
        "stop": sim.stop_reason,
        "seconds": perf_counter() - started,
    }, records


def table(policy: Policy) -> bytes:
    return policy.export_table_bytes() if isinstance(policy, QLearningPolicy) else b""


def paired(
    plan: TrainingPlan, seed: int, name: str, plain: Policy, observed: Policy
) -> tuple[dict, list[dict]]:
    training = name == "training"
    before = table(plain)
    require(before == table(observed), "input tables differ")
    reference, _ = run(plan, seed, plain, training, False)
    case, records = run(plan, seed, observed, training, True)
    cost = {"plain": reference.pop("seconds"), "observed": case.pop("seconds")}
    require(
        reference == case and table(plain) == table(observed),
        "observation changed trajectory",
    )
    require(training or before == table(observed), "frozen table changed")
    living = case["living"]
    n = plan.agents.population
    case.update(
        seed=str(seed),
        policy=name,
        seconds=cost,
        decisions=len(records),
        horizon=living[-1] / n,
        average=sum(living) / (n * plan.agents.duration),
        table=sha256(table(observed)).hexdigest() if before else None,
        **{a: rates(records, a) for a in FOOD},
    )
    return case, records


def coverage(records: list[dict]) -> list[dict]:
    visits = Counter()
    choices = Counter()
    updates = Counter()
    values = {}
    for r in records:
        i, state = r["agent_id"], r["row"]
        visits.update((i, state, a) for a in r["legal"])
        key = i, state, r["intended"]
        choices[key] += 1
        if "updated_value" in r:
            updates[key] += 1
            values[key] = r["updated_value"]
    return [
        {
            "agent": i,
            "row": s,
            "action": a,
            "visits": v,
            "choices": choices[i, s, a],
            "updates": updates[i, s, a],
            "value": values.get((i, s, a), 0.0),
        }
        for (i, s, a), v in sorted(visits.items())
    ]


def contrast(pairs: list[tuple[dict, dict]], metric: str) -> dict:
    def score(case: dict) -> float | None:
        return case["eat"]["choice_rate"] if metric == "eat" else case[metric]

    diffs = [
        x - y
        for f, h in pairs
        if (x := score(f)) is not None and (y := score(h)) is not None
    ]
    interval = None
    if len(diffs) >= 2:
        rng = Random(38000)
        samples = sorted(mean(rng.choices(diffs, k=len(diffs))) for _ in range(10000))
        interval = [samples[249], samples[9749]]
    return {
        "pairs": len(diffs),
        "mean": mean(diffs) if diffs else None,
        "interval": interval,
        "missing": [
            f["seed"] for f, h in pairs if score(f) is None or score(h) is None
        ],
        "reason": "fewer than two defined pairs" if interval is None else None,
    }


def audit(out: Path) -> dict:
    _, plan = study_plan()
    require(
        not set(ROOTS).intersection(plan.seeds.training)
        and not set(ROOTS).intersection((*plan.seeds.tuning, *plan.seeds.held_out)),
        "seed overlap",
    )
    cases = []
    training = []
    pairs = []
    n = plan.agents.population
    plain = QLearningPolicy(n, plan.learning)
    observed = TrackedLearner(n, plan.learning)

    def save(case: dict, records: list[dict]) -> None:
        path = out / f"{case['policy']}-{case['seed']}.json.gz"
        with gzip.open(path, "xt", encoding="utf8") as file:
            file.write(canonical_json({"case": case, "records": records}))
        cases.append(case)

    for seed, epsilon in zip(plan.seeds.training, plan.epsilon_schedule(), strict=True):
        plain.set_epsilon(epsilon)
        observed.set_epsilon(epsilon)
        case, records = paired(plan, seed, "training", plain, observed)
        case["epsilon"] = epsilon
        save(case, records)
        training.extend(records)
    archive = read_json(FREEZE)
    require(cases[-1]["table"] == archive["trained_table_sha256"], "archive mismatch")
    (out / "coverage.json").write_text(
        canonical_json(coverage(training)), encoding="utf8"
    )

    def frozen(data: bytes) -> QLearningPolicy:
        learner = QLearningPolicy(n, replace(plan.learning, epsilon=0), frozen=True)
        learner.import_table_bytes(data)
        return learner

    data = table(observed)
    zero = bytes(len(data))
    for seed in ROOTS:
        group = {}
        for name, left, right in (
            ("frozen", frozen(data), frozen(data)),
            ("zero", frozen(zero), frozen(zero)),
            ("heuristic", HeuristicPolicy(), HeuristicPolicy()),
            ("random", RandomPolicy(seed), RandomPolicy(seed)),
        ):
            case, records = paired(plan, seed, name, left, right)
            save(case, records)
            group[name] = case
        require(len({c["initial"] for c in group.values()}) == 1, "initial mismatch")
        pairs.append((group["frozen"], group["heuristic"]))
    return {
        "cases": cases,
        "contrasts": {m: contrast(pairs, m) for m in ("horizon", "average", "eat")},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    out = parser.parse_args().output
    out.mkdir(parents=True, exist_ok=False)
    start, cpu = perf_counter(), process_time()
    manifest = {
        "protocol": "food-v1",
        "roots": list(ROOTS),
        "versions": VERSIONS,
        "plan": study_plan()[0],
        "hardware": host_hardware(),
        "os": platform.platform(),
        "python": platform.python_version(),
        "lock": text_digest(LOCKFILE),
        "revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "dirty": bool(subprocess.check_output(["git", "status", "--porcelain"])),
    }
    try:
        manifest.update(audit(out))
    except Exception as exc:
        manifest["failure"] = repr(exc)
        raise
    finally:
        manifest.update(seconds=perf_counter() - start, cpu=process_time() - cpu)
        path = out / "manifest.tmp"
        path.write_text(
            json.dumps(manifest, indent=2, allow_nan=False), encoding="utf8"
        )
        path.rename(out / "manifest.json")


if __name__ == "__main__":
    main()
