"""The store's durability, the runner's resumability, and the suite's solvability."""

from __future__ import annotations

import json
from typing import ClassVar

import pytest

from arlab.agents.base import Action, Agent
from arlab.agents.stub import PROFILES, ScriptedAgent, build_agent
from arlab.harness.runner import run_seed_for, run_sweep, sweep_id_for
from arlab.harness.store import RunStore, run_id_for
from arlab.records import Reward, Run, Step, Sweep, ToolCall
from arlab.tasks.suite import build_suite


def _perfect_agent() -> ScriptedAgent:
    """An oracle: the scripted agent with every deviation rate at zero."""
    PROFILES.setdefault("perfect", dict.fromkeys(PROFILES["careful"], 0.0) | {"max_retries": 3})
    return ScriptedAgent(profile="perfect")


class TestStore:
    def test_a_run_survives_a_round_trip(self, store):
        store.upsert_sweep(Sweep("sw", "a"))
        run = Run(run_id_for("sw", "t1", 0), "sw", "t1", "a", 0, 1, status="completed")
        run.reward = Reward(1, 1, 1, ("db", "comm"), 1)
        run.steps = [
            Step(
                0,
                "tool_call",
                tool_call=ToolCall("find_customer", {"email": "x"}, True, None, "ok", 12, "d"),
            )
        ]
        store.save_run(run)
        loaded = store.load_runs("sw")[0]
        assert loaded.reward.total == 1
        assert loaded.steps[0].tool_call is not None
        assert loaded.steps[0].tool_call.arguments == {"email": "x"}

    def test_run_ids_are_deterministic(self):
        assert run_id_for("sw", "t", 2) == run_id_for("sw", "t", 2)

    def test_saving_twice_does_not_duplicate(self, store):
        store.upsert_sweep(Sweep("sw", "a"))
        run = Run(run_id_for("sw", "t1", 0), "sw", "t1", "a", 0, 1, status="completed")
        run.steps = [Step(0, "thought", text="hm")]
        store.save_run(run)
        store.save_run(run)
        assert len(store.load_runs("sw")) == 1
        assert len(store.load_steps(run.run_id)) == 1

    def test_recover_resets_an_interrupted_run(self, store):
        store.upsert_sweep(Sweep("sw", "a"))
        run = Run(run_id_for("sw", "t1", 0), "sw", "t1", "a", 0, 1)
        run.steps = [Step(0, "thought", text="partial")]
        store.claim_run(run)
        assert store.recover() == 1
        assert store.load_runs("sw", status="pending")
        assert store.load_steps(run.run_id) == []

    def test_recover_leaves_completed_runs_alone(self, store):
        store.upsert_sweep(Sweep("sw", "a"))
        run = Run(run_id_for("sw", "t1", 0), "sw", "t1", "a", 0, 1, status="completed")
        store.save_run(run)
        assert store.recover() == 0
        assert store.completed_run_ids("sw") == {run.run_id}

    def test_a_failed_transaction_rolls_back(self, store):
        store.upsert_sweep(Sweep("sw", "a"))
        with pytest.raises(RuntimeError), store.transaction() as conn:
            if True:
                conn.execute(
                    "INSERT INTO runs (run_id, sweep_id, task_id, agent_id,"
                    " trial_index, seed, status) VALUES"
                    " ('x','sw','t','a',0,1,'completed')"
                )
                raise RuntimeError("boom")
        assert store.load_runs("sw") == []

    def test_events_are_recorded(self, store):
        store.log("thing_happened", sweep_id="sw", detail=1)
        events = store.events("sw")
        assert events[0]["event"] == "thing_happened"
        assert json.loads(events[0]["detail"])["detail"] == 1

    def test_spend_starts_at_zero(self, store):
        assert store.spend_so_far("sw") == 0.0


class TestSweepIdentity:
    def test_the_same_configuration_gives_the_same_sweep_id(self):
        a = sweep_id_for("stub-careful", {"x": 1}, "suite", 5, 7)
        b = sweep_id_for("stub-careful", {"x": 1}, "suite", 5, 7)
        assert a == b

    @pytest.mark.parametrize(
        "changed",
        [
            {"agent_id": "stub-hasty"},
            {"config": {"x": 2}},
            {"trials": 3},
            {"seed": 8},
        ],
    )
    def test_any_change_gives_a_new_sweep_id(self, changed):
        base = {
            "agent_id": "stub-careful",
            "config": {"x": 1},
            "suite_id": "s",
            "trials": 5,
            "seed": 7,
        }
        updated = base | changed
        assert sweep_id_for(**base) != sweep_id_for(**updated)

    def test_run_seeds_differ_by_trial(self):
        seeds = {run_seed_for(1, "t", i) for i in range(5)}
        assert len(seeds) == 5

    def test_run_seeds_are_reproducible(self):
        assert run_seed_for(1, "t", 0) == run_seed_for(1, "t", 0)


class TestResume:
    def test_a_resumed_sweep_skips_completed_work(self, store, tasks):
        agent = build_agent("careful")
        slice_ = tasks[:6]
        first = run_sweep(store=store, agent=agent, tasks=slice_, trials_per_task=2)
        assert first.executed == 12
        assert first.skipped == 0
        second = run_sweep(store=store, agent=agent, tasks=slice_, trials_per_task=2)
        assert second.executed == 0
        assert second.skipped == 12
        assert second.sweep.sweep_id == first.sweep.sweep_id

    def test_resuming_does_not_double_count(self, store, tasks):
        agent = build_agent("careful")
        slice_ = tasks[:6]
        run_sweep(store=store, agent=agent, tasks=slice_, trials_per_task=2)
        run_sweep(store=store, agent=agent, tasks=slice_, trials_per_task=2)
        assert len(store.load_runs(status="completed")) == 12

    def test_an_interrupted_run_is_retried_and_replaces_itself(self, store, tasks):
        agent = build_agent("careful")
        slice_ = tasks[:3]
        run_sweep(store=store, agent=agent, tasks=slice_, trials_per_task=1)
        sweep_id = store.sweeps()[0].sweep_id
        victim = store.load_runs(sweep_id)[0]
        store.conn.execute("UPDATE runs SET status = 'running' WHERE run_id = ?", (victim.run_id,))
        result = run_sweep(store=store, agent=agent, tasks=slice_, trials_per_task=1)
        assert result.executed == 1
        assert len(store.load_runs(sweep_id)) == 3

    def test_a_replayed_run_is_identical(self, store, tasks):
        agent = build_agent("hasty")
        first = run_sweep(store=store, agent=agent, tasks=tasks[:8], trials_per_task=2)
        runs_a = {r.run_id: r.reward.total for r in store.load_runs(first.sweep.sweep_id)}
        with RunStore(store.path.with_name("second.sqlite3")) as other:
            second = run_sweep(
                store=other, agent=build_agent("hasty"), tasks=tasks[:8], trials_per_task=2
            )
            runs_b = {r.run_id: r.reward.total for r in other.load_runs(second.sweep.sweep_id)}
        assert runs_a == runs_b


class TestCaps:
    def test_the_step_cap_is_enforced(self, store, tasks):
        class Waffler(Agent):
            agent_id = "waffler"
            config: ClassVar[dict] = {}

            def act(self, ctx):
                return Action("say", text="Hello again.")

        result = run_sweep(
            store=store, agent=Waffler(), tasks=tasks[:1], trials_per_task=1, step_cap=5
        )
        run = store.load_runs(result.sweep.sweep_id)[0]
        agent_steps = sum(1 for s in run.steps if s.kind != "message" or s.role == "agent")
        assert agent_steps <= 5

    def test_the_cost_cap_stops_a_sweep(self, store, tasks):
        class Spender(Agent):
            agent_id = "spender"
            config: ClassVar[dict] = {}

            def act(self, ctx):
                self.last_cost_usd = 1.0
                return Action("finish")

        result = run_sweep(
            store=store, agent=Spender(), tasks=tasks[:10], trials_per_task=1, cost_cap_usd=3.0
        )
        assert result.stopped_early == "cost_cap"
        assert result.executed <= 4

    def test_an_agent_that_raises_does_not_kill_the_sweep(self, store, tasks):
        class Broken(Agent):
            agent_id = "broken"
            config: ClassVar[dict] = {}

            def act(self, ctx):
                raise RuntimeError("provider exploded")

        result = run_sweep(
            store=store, agent=Broken(), tasks=tasks[:2], trials_per_task=1, step_cap=3
        )
        assert result.executed == 2
        runs = store.load_runs(result.sweep.sweep_id)
        assert all(r.stop_reason == "escalated" for r in runs)


class TestSuite:
    def test_the_suite_is_the_right_size(self, tasks):
        assert 60 <= len(tasks) <= 100

    def test_every_category_is_represented(self, tasks):
        categories = {t.category for t in tasks}
        assert categories == {"read", "write", "escalate", "unanswerable", "policy_trap"}

    def test_task_ids_are_unique(self, tasks):
        ids = [t.task_id for t in tasks]
        assert len(set(ids)) == len(ids)

    def test_no_task_leaks_a_real_looking_contact(self, tasks):
        for task in tasks:
            email = task.caller.get("email")
            if email:
                assert email.endswith("example.invalid")

    def test_every_task_is_solvable_by_a_perfect_oracle(self, store, tasks):
        """The suite's own acceptance test.

        If a task cannot be passed with every deviation switched off and no
        transient tool failures, the task is broken, not the agent.
        """
        result = run_sweep(
            store=store,
            agent=_perfect_agent(),
            tasks=tasks,
            trials_per_task=1,
            transient_failure_rate=0.0,
        )
        runs = store.load_runs(result.sweep.sweep_id)
        unsolvable = sorted(r.task_id for r in runs if not r.success)
        assert unsolvable == [], f"unsolvable tasks: {unsolvable}"

    def test_a_different_data_seed_still_builds_a_suite(self):
        from arlab.domain.seed import build_database

        other = build_suite(build_database(99))
        assert 60 <= len(other) <= 100


class TestStubAgent:
    def test_profiles_differ_in_reliability(self, store, tasks):
        scores = {}
        for profile in ("careful", "hasty"):
            result = run_sweep(
                store=store, agent=build_agent(profile), tasks=tasks, trials_per_task=3
            )
            runs = store.load_runs(result.sweep.sweep_id)
            scores[profile] = sum(r.success for r in runs) / len(runs)
        assert scores["careful"] > scores["hasty"]

    def test_an_unknown_profile_is_refused(self):
        with pytest.raises(ValueError, match="unknown profile"):
            build_agent("telepathic")

    def test_the_same_seed_gives_the_same_deviations(self):
        a, b = build_agent("hasty"), build_agent("hasty")
        a.reset(42)
        b.reset(42)
        assert a.fate == b.fate
