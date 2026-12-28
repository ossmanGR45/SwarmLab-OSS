"""SL-039 schedule runner. All study data goes into a new local directory."""

import argparse
import gzip
import json
import platform
import subprocess
from collections import Counter
from dataclasses import asdict, replace
from hashlib import sha256
from pathlib import Path
from time import perf_counter, process_time

from food_audit import reconcile, require, table
from run_evaluation import LOCKFILE, VERSIONS, root_from, study_plan, text_digest
from run_pilot import host_hardware
from swarmlab.simulation.agents import Action
from swarmlab.simulation.baselines import HeuristicPolicy, RandomPolicy
from swarmlab.simulation.checkpoints import (
    MAX_CHECKPOINT_BYTES,
    BuildProvenance,
    SeedManifest,
    TrainingCheckpoint,
    TrainingPlan,
    load_checkpoint,
    save_checkpoint,
)
from swarmlab.simulation.economy import BUY_PRICE
from swarmlab.simulation.episode import PolicyEpisode
from swarmlab.simulation.ledger import Account, AccountKind, Commodity, LedgerEntry
from swarmlab.simulation.policy import Policy, Transition
from swarmlab.simulation.q_learning import QLearningPolicy, encode_observation
from swarmlab.simulation.reporting import canonical_json, state_digest
from swarmlab.simulation.rewards import QLearningReward
from swarmlab.simulation.scheduler import Simulation, TickResult
from swarmlab.simulation.training import restore_learner
from swarmlab.simulation.world import WorldConfig

HERE = Path(__file__).resolve().parent
PLAN = HERE / "budget-v1.json"
PROTOCOL = HERE / "TRAINING_BUDGET_PROTOCOL_V1.md"
BUDGETS = (20, 50, 100, 500, 1000)
BASELINES = ("zero", "heuristic", "random")
ACTIONS = tuple(Action)
INDEX = {a: i for i, a in enumerate(ACTIONS)}
BITS = {a: 1 << i for a, i in INDEX.items()}
FOOD = (Action.HARVEST, Action.EAT, Action.BUY)
DEVELOPMENT = tuple(range(38001, 38011))
LIMIT = 1024**3
COLUMNS = [
    "tick",
    "agent",
    "row",
    "legal_bits",
    "intended",
    "executed",
    "conflict",
    "food_here",
    "inventory",
    "energy",
    "energy_after",
]


def manifest() -> dict:
    prior, base = study_plan()

    def seed(label):
        return root_from("SwarmLab/SL-039/v1/" + label)

    training = [
        [seed(f"train/{r:02}/{j:04}") for j in range(1, 1001)] for r in range(1, 21)
    ]
    held = [seed(f"eval/{w:02}") for w in range(1, 31)]
    bootstrap = seed("bootstrap")
    reserved = {
        str(s)
        for s in (
            *DEVELOPMENT,
            42,
            *base.seeds.training,
            *base.seeds.tuning,
            *base.seeds.held_out,
        )
    }
    reserved.update(prior["pilot_roots"])
    reserved.update(
        root_from(f"SwarmLab/SL-028/seasonal-v2/evaluation/{w:02}")
        for w in range(1, 31)
    )
    roots = {s for group in training for s in group} | set(held) | {bootstrap}
    require(len(roots) == 20031 and roots.isdisjoint(reserved), "seed overlap")
    return {
        "study": "SL-039/v1",
        "training": training,
        "evaluation": held,
        "development": list(map(str, DEVELOPMENT)),
        "tuning": [],
        "bootstrap": bootstrap,
        "draws": 10000,
        "budgets": list(BUDGETS),
        "world": prior["world"],
        "agents": asdict(base.agents),
        "events": [],
        "learning": asdict(base.learning),
        "epsilon_end": base.epsilon_end,
        "versions": VERSIONS,
        "columns": COLUMNS,
        "actions": list(ACTIONS),
        "limits": {"seconds": 3600, "episode_seconds": 30, "bytes": LIMIT},
    }


def schedule(config: dict, rep: int, budget: int) -> TrainingPlan:
    _, base = study_plan()
    return replace(
        base,
        seeds=SeedManifest(
            tuple(map(int, config["training"][rep - 1][:budget])),
            (),
            tuple(map(int, config["evaluation"])),
        ),
    )


def check_buy(result: TickResult) -> None:
    expected = []
    for outcome in result.outcomes:
        if outcome.executed is Action.BUY:
            agent = Account(AccountKind.AGENT, outcome.agent_id)
            expected.extend(
                [
                    LedgerEntry(
                        result.tick,
                        Action.BUY,
                        Commodity.FOOD,
                        1,
                        Account(AccountKind.MARKET),
                        agent,
                    ),
                    LedgerEntry(
                        result.tick,
                        Action.BUY,
                        Commodity.CREDITS,
                        BUY_PRICE,
                        agent,
                        Account(AccountKind.TREASURY),
                    ),
                ]
            )
    actual = [e for e in result.ledger if e.reason is Action.BUY]
    require(Counter(expected) == Counter(actual), "buy ledger mismatch")


class Learner(QLearningPolicy):
    def __init__(self, plan: TrainingPlan):
        super().__init__(plan.agents.population, plan.learning)
        self.visits = Counter()
        self.choices = Counter()
        self.updates = Counter()

    def learn(self, t: Transition) -> None:
        super().learn(t)
        self.updates[
            t.observation.agent.id, encode_observation(t.observation), t.intended
        ] += 1

    def coverage(self) -> list:
        require(self.choices == self.updates, "unmatched training callbacks")
        return [
            [*k, v, self.choices[k], self.updates[k]]
            for k, v in sorted(self.visits.items())
        ]


def episode(
    plan: TrainingPlan, seed: int, policy: Policy, deadline: float
) -> tuple[dict, list]:
    start, cpu = perf_counter(), process_time()
    training = isinstance(policy, Learner)
    before = table(policy)
    sim = Simulation.with_market(
        WorldConfig(plan.width, plan.height, seed), plan.agents
    )
    initial = state_digest(sim.snapshot())
    ep = PolicyEpisode(
        sim,
        policy,
        seed=seed,
        learning=training,
        reward=QLearningReward(plan.agents.energy_cap) if training else None,
    )
    rows = []
    living = []
    digest = sha256()
    capture = {i: {} for i in range(plan.agents.population)}
    while sim.stop_reason is None and perf_counter() < min(deadline, start + 30):
        result = ep.step(capture=capture)
        reconcile(result)
        check_buy(result)
        living.append(sum(a.alive for a in result.snapshot.agents))
        outcomes = []
        for o in result.outcomes:
            i = o.agent_id
            obs, mask = ep.inputs[i]
            row = encode_observation(obs)
            if isinstance(policy, Learner):
                policy.visits.update((i, row, a) for a in mask)
                policy.choices[i, row, o.intended] += 1
            outcomes.append((i, o.intended, o.executed))
            rows.append(
                (
                    result.tick,
                    i,
                    row,
                    sum(BITS[a] for a in mask),
                    INDEX[o.intended],
                    INDEX[o.executed],
                    o.conflict_reason,
                    obs.food_here,
                    obs.agent.food,
                    obs.agent.energy,
                    result.snapshot.agents[i].energy,
                )
            )
        digest.update((canonical_json(outcomes) + "\n").encode("ascii"))
    after = table(policy)
    require(training or before == after, "frozen mutation")
    case = {
        "seed": str(seed),
        "initial": initial,
        "final": state_digest(sim.snapshot()),
        "actions": digest.hexdigest(),
        "table": sha256(after).hexdigest() if after else None,
        "living": living,
        "stop": sim.stop_reason or "timeout",
        "ticks": len(living),
        "decisions": len(rows),
        "seconds": perf_counter() - start,
        "cpu": process_time() - cpu,
    }
    return case, rows


def frozen(name: str, seed: int, checkpoint: TrainingCheckpoint | None) -> Policy:
    if name == "heuristic":
        return HeuristicPolicy()
    if name == "random":
        return RandomPolicy(seed)
    if name == "zero":
        return QLearningPolicy(10, frozen=True)
    if checkpoint is None:
        raise ValueError("missing checkpoint")
    return restore_learner(checkpoint, epsilon=0, frozen=True)


def fingerprint(case: dict) -> tuple:
    return tuple(
        case[k] for k in ("initial", "final", "actions", "living", "table", "stop")
    )


class Study:
    def __init__(self, out: Path):
        self.start, self.cpu = perf_counter(), process_time()
        self.deadline = self.start + 3600
        self.out = out
        self.size = 0
        self.initial = {}
        self.pre = {}
        self.failures = []
        self.models = {}
        self.config = manifest()
        require(json.loads(PLAN.read_bytes()) == self.config, "manifest drift")
        require(
            not subprocess.check_output(["git", "status", "--porcelain"]), "dirty tree"
        )
        revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip()
        self.build = BuildProvenance.capture(
            source_revision=revision, dependency_lock_sha256=text_digest(LOCKFILE)
        )
        out.mkdir(parents=True, exist_ok=False)
        for name in ("raw", "models", "coverage"):
            (out / name).mkdir()
        self.write(
            "freeze.json",
            {
                "build": asdict(self.build),
                "host": host_hardware(),
                "python": platform.python_version(),
                "hashes": {
                    p.name: text_digest(p)
                    for p in (
                        PLAN,
                        PROTOCOL,
                        Path(__file__),
                        HERE / "budget_analysis.py",
                        HERE / "food_audit.py",
                        LOCKFILE,
                    )
                },
            },
        )

    def guard(self, extra: int = 0):
        require(perf_counter() < self.deadline, "global deadline")
        require(self.size + extra < LIMIT - 33 * 1024 * 1024, "storage limit")

    def write(self, name: str, data: object, append=False):
        payload = (canonical_json(data) + "\n").encode()
        if name.endswith(".gz"):
            payload = gzip.compress(payload, compresslevel=3, mtime=0)
        self.guard(len(payload))
        path = self.out / name
        if append:
            with path.open("ab") as f:
                f.write(payload)
        else:
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(payload)
            tmp.rename(path)
        self.size += len(payload)
        return len(payload)

    def record(self, phase, name, plan, seed, policy, epsilon=None):
        self.guard()
        self.current = (phase, name, str(seed))
        case, rows = episode(plan, seed, policy, self.deadline)
        require(
            self.initial.setdefault(seed, case["initial"]) == case["initial"],
            "initial mismatch",
        )
        case.update(phase=phase, model=name, epsilon=epsilon)
        case["raw_bytes"] = self.write(
            f"raw/{phase}-{name}.gz", {"case": case, "rows": rows}, True
        )
        self.write("cases.jsonl", case, True)
        if case["stop"] == "timeout":
            self.failures.append(self.current)
        return case

    def train(self):
        for rep in range(1, len(self.config["training"]) + 1):
            for budget in BUDGETS:
                name = f"{rep:02}-{budget}"
                plan = schedule(self.config, rep, budget)
                learner = Learner(plan)
                for seed, eps in zip(
                    plan.seeds.training, plan.epsilon_schedule(), strict=True
                ):
                    learner.set_epsilon(eps)
                    case = self.record("training", name, plan, seed, learner, eps)
                    if case["stop"] == "timeout":
                        break
                else:
                    checkpoint = TrainingCheckpoint(plan, self.build, table(learner))
                    check = self.record(
                        "check", name, plan, 38001, frozen(name, 38001, checkpoint)
                    )
                    self.pre[name] = fingerprint(check)
                    self.guard(MAX_CHECKPOINT_BYTES)
                    path = self.out / f"models/{name}.json"
                    save_checkpoint(path, checkpoint)
                    self.size += path.stat().st_size
                    require(load_checkpoint(path) == checkpoint, "reload mismatch")
                    coverage = learner.coverage()
                    self.write(f"coverage/{name}.gz", coverage)
                    self.models[name] = {
                        "file": sha256(path.read_bytes()).hexdigest(),
                        "table": checkpoint.table_sha256,
                        "visited": len(coverage),
                        "updated": len(learner.updates),
                        "schema": plan.checkpoint_schema,
                    }
                print(
                    name, round(perf_counter() - self.start, 1), self.size, flush=True
                )
        self.write("models.json", self.models)

    def evaluate(self, phase):
        plan = schedule(self.config, 1, 20)
        for name in (*self.models, *BASELINES):
            checkpoint = None
            if name in self.models:
                path = self.out / f"models/{name}.json"
                require(
                    sha256(path.read_bytes()).hexdigest() == self.models[name]["file"],
                    "checkpoint drift",
                )
                checkpoint = load_checkpoint(path)
            for seed in map(int, self.config[phase]):
                case = self.record(
                    phase, name, plan, seed, frozen(name, seed, checkpoint)
                )
                if (
                    seed == 38001
                    and name in self.pre
                    and "timeout" not in (self.pre[name][-1], case["stop"])
                ):
                    require(
                        self.pre[name] == fingerprint(case),
                        "reload trajectory mismatch",
                    )

    def cost(self):
        return {
            "wall": perf_counter() - self.start,
            "cpu": process_time() - self.cpu,
            "bytes": self.size,
            "failures": self.failures,
        }

    def execute(self):
        try:
            self.train()
            self.write("training.json", self.cost())
            self.evaluate("development")
            self.write("development.json", self.cost())
            print("development complete", self.cost(), flush=True)
            self.evaluate("evaluation")
            self.write("complete.json", self.cost())
            print("complete", self.cost(), flush=True)
        except Exception as exc:
            (self.out / "invalid.json").write_text(
                canonical_json(
                    {"error": repr(exc), "case": getattr(self, "current", None)}
                )
            )
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--manifest", action="store_true")
    args = parser.parse_args()
    if args.manifest:
        with args.output.open("x", encoding="utf8", newline="\n") as file:
            json.dump(manifest(), file, indent=2)
            file.write("\n")
    else:
        Study(args.output).execute()
