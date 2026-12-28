from dataclasses import replace

import pytest
from food_audit import TrackedLearner, coverage, rates, reconcile
from swarmlab.simulation.agents import Action, AgentConfig
from swarmlab.simulation.policy import TerminalReason, Transition, observe
from swarmlab.simulation.q_learning import encode_observation
from swarmlab.simulation.scheduler import Simulation
from swarmlab.simulation.world import WorldConfig


def test_contested_harvest():
    sim = Simulation.with_market(WorldConfig(10, 10), AgentConfig(population=500))
    tick = sim.step(
        lambda snapshot, agent, legal: (
            Action.HARVEST if Action.HARVEST in legal else Action.WAIT
        )
    )
    reconcile(tick)
    rows = [
        {
            "legal": [o.intended],
            "agent_id": o.agent_id,
            "intended": o.intended,
            "executed": o.executed,
            "conflict_reason": o.conflict_reason,
        }
        for o in tick.outcomes
    ]
    counts = rates(rows, Action.HARVEST)
    assert counts["conflicts"] > 0
    assert counts["units"] == counts["choices"] - counts["conflicts"]
    with pytest.raises(ValueError, match="ledger"):
        reconcile(replace(tick, ledger=()))


def test_no_opportunities():
    empty = rates([], Action.EAT)
    assert empty["choice_rate"] is None and empty["choice_reason"] == "no opportunities"
    assert empty["execution_rate"] is None and empty["execution_reason"] == "no choices"


def test_zero_update():
    snap = Simulation.with_market().snapshot()
    obs = observe(0, snap.agents[0], snap.world, snap.market)
    policy = TrackedLearner(1)
    policy.reset(0)
    legal = (Action.WAIT, Action.REST)
    policy.learn(
        Transition(
            obs,
            legal,
            Action.WAIT,
            Action.WAIT,
            None,
            (),
            terminal_reason=TerminalReason.DEATH,
        )
    )
    row = encode_observation(obs)
    update = policy.updates[0, 0]
    rest, wait = coverage(
        [
            {
                "agent_id": 0,
                "row": row,
                "intended": Action.WAIT,
                "legal": legal,
                "updated_value": update["value"],
            }
        ]
    )
    assert rest["updates"] == 0 and wait["updates"] == 1
    assert rest["value"] == wait["value"] == policy.q_value(0, row, Action.EAT) == 0
