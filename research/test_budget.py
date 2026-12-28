import json
from dataclasses import replace
from time import perf_counter

import budget_run as run
import pytest
from budget_analysis import draws, effect, interval, records, summarize
from swarmlab.simulation.agents import Action, AgentConfig
from swarmlab.simulation.checkpoints import SeedManifest
from swarmlab.simulation.training import train
from swarmlab.simulation.world import WorldConfig


def test_instrumentation():
    plan = replace(
        run.schedule(run.manifest(), 1, 20), seeds=SeedManifest((38001, 38002))
    )
    plain = train(plan)
    policy = run.Learner(plan)
    for report in plain.episodes:
        policy.set_epsilon(report.epsilon)
        case, rows = run.episode(plan, int(report.seed), policy, perf_counter() + 30)
        assert case["actions"] == report.actions_sha256
        assert case["initial"] == report.initial_state_sha256
        assert len(rows) == case["decisions"]
    assert policy.export_table_bytes() == plain.checkpoint.table_bytes
    assert policy.coverage()


def test_buy():
    sim = run.Simulation.with_market(WorldConfig(10, 10), AgentConfig(population=500))
    result = sim.step(
        lambda snap, agent, legal: Action.BUY if Action.BUY in legal else Action.WAIT
    )
    run.check_buy(result)
    for commodity in run.Commodity:
        with pytest.raises(ValueError, match="buy ledger"):
            run.check_buy(
                replace(
                    result,
                    ledger=tuple(e for e in result.ledger if e.commodity != commodity),
                )
            )


def test_draws():
    w = list(draws(42, 100))
    y = effect([1] * 600, w)
    assert y["joint"]["ci"] == [1, 1]
    assert effect([None] * 600, w)["joint"]["ci"] is None
    assert effect([0] * 600, w, False)["joint"]["ci"] is None
    assert interval(list(range(1, 10001)), True) == [250, 9750]
    for axis in (0, 1):
        v = [float((i // 30 if axis == 0 else i % 30) == 0) for i in range(600)]
        d = effect(v, w)
        assert d["joint"] == d[("training", "world")[axis]]
        assert d["joint"]["ci"][0] < d["joint"]["ci"][1]


def test_smoke(tmp_path, monkeypatch):
    config = run.manifest()
    config.update(
        training=[["38002", "38003"]], development=["38001"], evaluation=["38004"]
    )
    plan = tmp_path / "fixture.json"
    plan.write_text(json.dumps(config))
    monkeypatch.setattr(run, "PLAN", plan)
    monkeypatch.setattr(run, "manifest", lambda: config)
    monkeypatch.setattr(run, "BUDGETS", (1, 2))
    monkeypatch.setattr(
        run.subprocess,
        "check_output",
        lambda cmd, **k: "fixture" if "rev-parse" in cmd else "",
    )
    out = tmp_path / "study"
    run.Study(out).execute()
    assert len(json.loads((out / "models.json").read_bytes())) == 2
    assert len(list(records(out / "raw/training-01-2.gz"))) == 2
    data = next(records(out / "raw/evaluation-zero.gz"))
    assert summarize(data["case"], data["rows"], None)["eat_choice_rate"] is None
