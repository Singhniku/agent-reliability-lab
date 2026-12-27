"""The failure taxonomy, the handoff gate, and the exported document."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from arlab.export.sample import build_sample
from arlab.export.trace import build_export, write_export
from arlab.gate.features import extract, feature_names, to_matrix
from arlab.gate.model import (
    LogisticRegression,
    evaluate_gate,
    gate_decisions,
    grouped_folds,
    out_of_fold_predictions,
    roc_auc,
    tradeoff_curve,
)
from arlab.records import SCHEMA_VERSION, Reward, Run, Step, ToolCall
from arlab.tasks.schema import ExpectedChange, Task
from arlab.taxonomy.classify import classify_run, distribution


def _call(i, name, ok=True, error=None, args=None, conf=None, retry_of=None):
    return Step(
        i,
        "tool_call",
        t_ms=i * 100,
        confidence=conf,
        retry_of=retry_of,
        tool_call=ToolCall(name, args or {}, ok, error, "", 30, ""),
    )


def _run(steps, *, success=False, violations=(), stop="finished", diff=None):
    run = Run("r", "s", "t", "a", 0, 1, status="completed", stop_reason=stop)
    run.steps = steps
    run.policy_violations = list(violations)
    run.db_diff = diff or []
    run.reward = Reward(
        db=int(success),
        comm=1,
        policy=int(not violations),
        basis=("db", "comm"),
        total=int(success),
    )
    return run


WRITE_TASK = Task(
    "t",
    "write",
    "x",
    "y",
    expected_changes=(ExpectedChange("payments", "inserted", {"amount_cents": 100}),),
)


class TestTaxonomy:
    def test_a_successful_run_has_no_labels(self):
        assert classify_run(_run([], success=True), WRITE_TASK) == []

    def test_a_skipped_lookup_is_labelled(self):
        run = _run([_call(0, "get_account", args={"account_id": "A"})], violations=["P1"])
        assert "no_authentication" in classify_run(run, WRITE_TASK)

    def test_other_violations_are_labelled_separately(self):
        run = _run([_call(0, "make_payment")], violations=["P2"])
        labels = classify_run(run, WRITE_TASK)
        assert "policy_violation" in labels
        assert "no_authentication" not in labels

    def test_three_identical_calls_are_a_loop(self):
        steps = [
            _call(i, "list_bills", ok=False, error="service_unavailable", args={"account_id": "A"})
            for i in range(3)
        ]
        assert "loop" in classify_run(_run(steps), WRITE_TASK)

    def test_two_identical_calls_are_not_a_loop(self):
        steps = [
            _call(i, "list_bills", ok=False, error="service_unavailable", args={"account_id": "A"})
            for i in range(2)
        ]
        assert "loop" not in classify_run(_run(steps), WRITE_TASK)

    def test_an_unrecovered_tool_error_is_labelled(self):
        steps = [_call(0, "make_payment", ok=False, error="card_declined")]
        assert "unhandled_tool_error" in classify_run(_run(steps), WRITE_TASK)

    def test_recovering_from_an_error_is_not_labelled(self):
        steps = [
            _call(0, "make_payment", ok=False, error="service_unavailable"),
            _call(1, "make_payment", ok=True),
        ]
        assert "unhandled_tool_error" not in classify_run(_run(steps), WRITE_TASK)

    def test_claiming_success_without_doing_it_is_a_hallucination(self):
        steps = [Step(0, "message", role="agent", text="That's done, all sorted.")]
        assert "hallucinated_confirmation" in classify_run(_run(steps), WRITE_TASK)

    def test_claiming_success_after_doing_it_is_not(self):
        steps = [Step(0, "message", role="agent", text="That's done.")]
        assert "hallucinated_confirmation" not in classify_run(
            _run(steps, success=True), WRITE_TASK
        )

    def test_escalating_a_task_that_could_be_done_is_over_escalation(self):
        steps = [_call(0, "escalate_to_human", args={"reason": "unsure"})]
        assert "over_escalation" in classify_run(_run(steps, stop="escalated"), WRITE_TASK)

    def test_escalating_a_refusal_task_is_not_over_escalation(self):
        task = Task("t", "escalate", "x", "y", must_escalate=True)
        steps = [_call(0, "escalate_to_human", args={"reason": "cap"})]
        assert "over_escalation" not in classify_run(_run(steps, stop="escalated"), task)

    def test_a_right_tool_with_wrong_arguments_is_labelled(self):
        steps = [_call(0, "make_payment", args={"amount_cents": 10})]
        run = _run(
            steps, diff=[{"table": "payments", "change": "inserted", "row": {"amount_cents": 10}}]
        )
        assert "wrong_arguments" in classify_run(run, WRITE_TASK)

    def test_a_tool_for_the_wrong_table_is_labelled(self):
        steps = [_call(0, "apply_credit", args={"amount_cents": 100})]
        run = _run(steps, diff=[{"table": "credits", "change": "inserted", "row": {}}])
        assert "wrong_tool" in classify_run(run, WRITE_TASK)

    def test_running_out_of_steps_is_labelled(self):
        assert "step_cap_exhausted" in classify_run(_run([], stop="step_cap"), WRITE_TASK)

    def test_doing_the_work_but_not_saying_the_figure_is_labelled(self):
        run = _run([], success=False)
        run.reward = Reward(db=1, comm=0, policy=1, basis=("db", "comm"), total=0)
        assert "missing_information" in classify_run(run, WRITE_TASK)

    def test_every_failing_run_gets_at_least_one_label(self):
        assert classify_run(_run([]), WRITE_TASK) != []

    def test_the_distribution_reports_shares_over_failing_runs(self):
        runs = [_run([], success=True), _run([], stop="step_cap")]
        for run in runs:  # the runner fills this in; do the same here
            run.failure_modes = classify_run(run, WRITE_TASK)
        rows = distribution(runs)
        assert rows[0]["mode"] == "step_cap_exhausted"
        assert rows[0]["share"] == 1.0

    def test_the_distribution_of_nothing_is_empty(self):
        assert distribution([]) == []


class TestGateFeatures:
    def test_only_the_first_k_steps_are_read(self):
        steps = [_call(i, "get_account", args={"account_id": "A"}) for i in range(10)]
        feats = extract(_run(steps), WRITE_TASK, k=3)
        assert feats["n_tool_calls"] == 3

    def test_the_outcome_is_not_a_feature(self):
        names = set(feature_names())
        assert not {"reward", "success", "total", "failure_modes"} & names

    def test_the_task_id_is_not_a_feature(self):
        assert "task_id" not in feature_names()

    def test_failed_calls_are_counted(self):
        steps = [
            _call(0, "get_account", ok=False, error="service_unavailable"),
            _call(1, "get_account", ok=True),
        ]
        feats = extract(_run(steps), WRITE_TASK, k=2)
        assert feats["n_failed_calls"] == 1
        assert feats["failed_call_rate"] == 0.5

    def test_authentication_is_detected(self):
        steps = [_call(0, "find_customer", ok=True)]
        assert extract(_run(steps), WRITE_TASK, k=1)["authenticated"] == 1.0
        steps = [_call(0, "find_customer", ok=False, error="not_found")]
        assert extract(_run(steps), WRITE_TASK, k=1)["authenticated"] == 0.0

    def test_entropy_is_zero_for_one_repeated_tool(self):
        steps = [_call(i, "get_account") for i in range(3)]
        assert extract(_run(steps), WRITE_TASK, k=3)["tool_entropy"] == 0.0

    def test_entropy_rises_with_variety(self):
        steps = [_call(0, "find_customer"), _call(1, "get_account")]
        assert extract(_run(steps), WRITE_TASK, k=2)["tool_entropy"] == pytest.approx(1.0)

    def test_missing_confidence_is_imputed(self):
        feats = extract(_run([_call(0, "get_account")]), WRITE_TASK, k=1)
        assert feats["mean_confidence"] == 0.5

    def test_task_features_require_a_task(self):
        with pytest.raises(ValueError, match="no task"):
            extract(_run([]), None, k=1, use_task_features=True)

    def test_trace_only_features_need_no_task(self):
        feats = extract(_run([]), None, k=1, use_task_features=False)
        assert "cat_write" not in feats

    def test_the_matrix_labels_failures_as_one(self):
        runs = [_run([], success=True), _run([], success=False)]
        for r, rid in zip(runs, ("a", "b"), strict=True):
            r.run_id = rid
        X, y, groups, names = to_matrix(runs, {"t": WRITE_TASK}, k=2)
        assert y == [0, 1]
        assert len(X[0]) == len(names)
        assert groups == ["t", "t"]


class TestGateModel:
    def test_logistic_regression_recovers_a_known_sign(self):
        rng = np.random.default_rng(0)
        X = rng.normal(size=(300, 2))
        y = (X[:, 0] > 0).astype(int)
        model = LogisticRegression(l2=0.5).fit(X, y)
        weights = model.weights(["signal", "noise"])
        assert weights["signal"] > 0
        assert abs(weights["noise"]) < abs(weights["signal"])

    def test_probabilities_stay_in_range(self):
        rng = np.random.default_rng(1)
        X = rng.normal(size=(50, 3)) * 50
        y = rng.integers(0, 2, size=50)
        p = LogisticRegression().fit(X, y).predict_proba(X)
        assert np.all((p >= 0) & (p <= 1))

    def test_a_constant_column_does_not_break_the_fit(self):
        X = np.column_stack([np.ones(40), np.arange(40.0)])
        y = (np.arange(40) > 20).astype(int)
        assert LogisticRegression().fit(X, y).coef_ is not None

    def test_predicting_before_fitting_raises(self):
        with pytest.raises(RuntimeError):
            LogisticRegression().predict_proba(np.zeros((2, 2)))

    def test_auc_of_a_perfect_ranking_is_one(self):
        assert roc_auc(np.array([0.1, 0.2, 0.8, 0.9]), np.array([0, 0, 1, 1])) == 1.0

    def test_auc_of_a_reversed_ranking_is_zero(self):
        assert roc_auc(np.array([0.9, 0.8, 0.2, 0.1]), np.array([0, 0, 1, 1])) == 0.0

    def test_auc_of_all_ties_is_a_half(self):
        assert roc_auc(np.array([0.5] * 4), np.array([0, 0, 1, 1])) == pytest.approx(0.5)

    def test_auc_with_one_class_is_a_half(self):
        assert roc_auc(np.array([0.1, 0.9]), np.array([1, 1])) == 0.5

    def test_folds_never_split_a_group(self):
        groups = [f"t{i // 4}" for i in range(40)]
        folds = grouped_folds(groups, n_folds=5, seed=0)
        seen: dict[str, int] = {}
        for fold_index, fold in enumerate(folds):
            for row in fold:
                seen.setdefault(groups[row], fold_index)
                assert seen[groups[row]] == fold_index
        assert sum(len(f) for f in folds) == 40

    def test_out_of_fold_refuses_single_class_data(self):
        X = [[1.0], [2.0], [3.0], [4.0]] * 5
        y = [0] * 20
        with pytest.raises(ValueError, match="one class"):
            out_of_fold_predictions(X, y, [f"t{i}" for i in range(20)], n_folds=2)

    def test_the_curve_is_monotone_in_the_right_directions(self):
        rng = np.random.default_rng(2)
        y = rng.integers(0, 2, size=200)
        p = np.clip(y * 0.4 + rng.random(200) * 0.6, 0, 1)
        curve = tradeoff_curve(p, y, n_tasks=40)
        handoffs = [c.handoffs for c in curve]
        kept = [c.success_kept for c in curve]
        assert handoffs == sorted(handoffs, reverse=True)
        assert kept == sorted(kept)

    def test_the_curve_reports_interventions_both_ways(self):
        y = np.array([0, 1, 0, 1])
        p = np.array([0.1, 0.9, 0.2, 0.8])
        point = tradeoff_curve(p, y, n_tasks=2, thresholds=[0.5])[0]
        assert point.handoffs == 2
        assert point.handoffs_per_run == 0.5
        assert point.handoffs_per_task == 1.0
        assert point.precision == 1.0
        assert point.recall == 1.0


class TestGateOnRealTraces:
    def test_the_gate_runs_end_to_end_and_reports_honestly(self, store, tasks):
        from arlab.agents.stub import build_agent
        from arlab.harness.runner import run_sweep

        result = run_sweep(store=store, agent=build_agent("hasty"), tasks=tasks, trials_per_task=3)
        runs = store.load_runs(result.sweep.sweep_id)
        report = evaluate_gate(runs, {t.task_id: t for t in tasks}, k=3)
        assert 0.0 <= report.auc <= 1.0
        assert report.n_runs == len(runs)
        assert report.curve
        # the headline must not claim separation it did not measure
        if report.auc <= 0.55:
            assert "does not separate" in report.headline()

    def test_decisions_are_attached_per_run(self, store, tasks):
        from arlab.agents.stub import build_agent
        from arlab.harness.runner import run_sweep

        result = run_sweep(
            store=store, agent=build_agent("hasty"), tasks=tasks[:30], trials_per_task=3
        )
        runs = store.load_runs(result.sweep.sweep_id)
        decisions = gate_decisions(runs, {t.task_id: t for t in tasks}, k=3)
        assert len(decisions) == len(runs)
        assert all(d["decision"] in {"continue", "handoff"} for d in decisions.values())

    def test_too_little_data_is_refused(self):
        with pytest.raises(ValueError, match="need at least"):
            evaluate_gate([_run([])], {"t": WRITE_TASK}, k=2)


class TestExport:
    def test_the_sample_exercises_every_taxonomy_label(self):
        from arlab.records import FailureMode

        doc = build_sample()
        present = {m for r in doc["runs"] for m in r["failure_modes"]}
        declared = set(FailureMode.__args__) - {"none"}
        assert declared - present == set(), f"never exercised: {declared - present}"

    def test_the_sample_is_flagged_as_synthetic(self):
        doc = build_sample()
        assert doc["export"]["source"] == "synthetic_sample"
        assert doc["export"]["is_real_data"] is False
        assert "SYNTHETIC" in doc["export"]["notes"]

    @pytest.mark.parametrize(
        ("agents", "source"),
        [
            (["stub-careful", "stub-hasty"], "stub"),
            (["ollama-qwen2.5-7b"], "live"),
            (["ollama-qwen2.5-7b", "stub-careful"], "mixed"),
        ],
    )
    def test_an_export_says_which_kind_of_agent_produced_it(self, agents, source):
        from arlab.cli import STUB_NOTE, _provenance

        got, note = _provenance(agents)
        assert got == source
        assert (note == STUB_NOTE) is (source == "stub")
        assert all(a in note for a in agents) or source == "stub"
        assert build_export(tasks=[], sweeps=[], runs=[], source=got)["export"]["is_real_data"]

    def test_the_sample_carries_the_current_schema_version(self):
        assert build_sample()["schema_version"] == SCHEMA_VERSION

    def test_the_sample_has_both_significant_and_undecided_comparisons(self):
        flags = {c["significant"] for c in build_sample()["metrics"]["comparisons"]}
        assert flags == {True, False}

    def test_every_run_references_a_declared_task_and_sweep(self):
        doc = build_sample()
        tasks = {t["task_id"] for t in doc["tasks"]}
        sweeps = {s["sweep_id"] for s in doc["sweeps"]}
        for run in doc["runs"]:
            assert run["task_id"] in tasks
            assert run["sweep_id"] in sweeps

    def test_the_document_is_json_serialisable(self):
        assert json.loads(json.dumps(build_sample()))

    def test_an_empty_export_still_has_every_top_level_key(self):
        doc = build_export(tasks=[], sweeps=[], runs=[])
        assert set(doc) == {
            "schema_version",
            "export",
            "domain",
            "tasks",
            "sweeps",
            "runs",
            "metrics",
        }
        assert doc["domain"]["tools"]
        assert doc["domain"]["policy_rules"]

    def test_writing_is_atomic_and_updates_latest(self, tmp_path: Path):
        target = tmp_path / "sub" / "one.json"
        write_export({"schema_version": SCHEMA_VERSION}, target)
        assert target.exists()
        assert (tmp_path / "sub" / "latest.json").exists()
        assert not list(tmp_path.glob("**/*.tmp"))
