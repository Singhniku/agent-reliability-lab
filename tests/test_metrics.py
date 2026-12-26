"""The metrics maths, against values computed by hand.

``pass^k`` and the bootstrap are the numbers every claim in the README rests on,
so they are checked against arithmetic done on paper rather than against the
implementation's own output.
"""

from __future__ import annotations

from math import comb

import numpy as np
import pytest

from arlab.metrics.bootstrap import paired_bootstrap
from arlab.metrics.passk import (
    cluster_bootstrap,
    pass_at_k_task,
    pass_hat_curve,
    pass_hat_k_task,
    successes_by_task,
)
from arlab.records import Reward, Run


def _run(task_id: str, trial: int, success: bool, agent: str = "a") -> Run:
    run = Run(f"{agent}:{task_id}:{trial}", "sw", task_id, agent, trial, 0, status="completed")
    run.reward = Reward(db=int(success), comm=1, policy=1, basis=("db", "comm"), total=int(success))
    return run


class TestPassHatK:
    """pass^k = C(c, k) / C(n, k), averaged over tasks."""

    @pytest.mark.parametrize(
        ("successes", "trials", "k", "expected"),
        [
            # n=5, c=3: C(3,1)/C(5,1)=3/5, C(3,2)/C(5,2)=3/10, C(3,3)/C(5,3)=1/10
            (3, 5, 1, 0.6),
            (3, 5, 2, 0.3),
            (3, 5, 3, 0.1),
            (3, 5, 4, 0.0),
            (3, 5, 5, 0.0),
            # all trials pass: every k is 1
            (5, 5, 1, 1.0),
            (5, 5, 5, 1.0),
            # none pass: every k is 0
            (0, 5, 1, 0.0),
            (0, 5, 5, 0.0),
            # n=4, c=2: C(2,2)/C(4,2) = 1/6
            (2, 4, 2, 1 / 6),
        ],
    )
    def test_hand_computed(self, successes, trials, k, expected):
        assert pass_hat_k_task(successes, trials, k) == pytest.approx(expected)

    def test_matches_the_formula_everywhere(self):
        for n in range(1, 9):
            for c in range(n + 1):
                for k in range(1, n + 1):
                    assert pass_hat_k_task(c, n, k) == pytest.approx(comb(c, k) / comb(n, k))

    def test_is_non_increasing_in_k(self):
        values = [pass_hat_k_task(6, 8, k) for k in range(1, 9)]
        assert values == sorted(values, reverse=True)

    def test_k_above_trials_is_undefined(self):
        with pytest.raises(ValueError, match="undefined"):
            pass_hat_k_task(3, 5, 6)

    def test_rejects_impossible_counts(self):
        with pytest.raises(ValueError):
            pass_hat_k_task(6, 5, 1)
        with pytest.raises(ValueError):
            pass_hat_k_task(-1, 5, 1)
        with pytest.raises(ValueError):
            pass_hat_k_task(1, 0, 1)


class TestPassAtK:
    """pass@k = 1 - C(n-c, k) / C(n, k)."""

    @pytest.mark.parametrize(
        ("successes", "trials", "k", "expected"),
        [
            (3, 5, 1, 0.6),
            (3, 5, 2, 0.9),  # 1 - C(2,2)/C(5,2) = 1 - 1/10
            (3, 5, 3, 1.0),  # C(2,3) = 0
            (0, 5, 5, 0.0),
            (1, 4, 2, 0.5),  # 1 - C(3,2)/C(4,2) = 1 - 3/6
        ],
    )
    def test_hand_computed(self, successes, trials, k, expected):
        assert pass_at_k_task(successes, trials, k) == pytest.approx(expected)

    def test_agrees_with_pass_hat_at_k_one(self):
        for c in range(6):
            assert pass_at_k_task(c, 5, 1) == pytest.approx(pass_hat_k_task(c, 5, 1))

    def test_is_non_decreasing_in_k(self):
        values = [pass_at_k_task(2, 8, k) for k in range(1, 9)]
        assert values == sorted(values)


class TestClusterBootstrap:
    """The interval must cover the mean and shrink as clusters are added."""

    def test_point_estimate_is_the_mean(self):
        est = cluster_bootstrap([0.0, 0.5, 1.0], seed=7)
        assert est.value == pytest.approx(0.5)

    def test_interval_brackets_the_point(self):
        est = cluster_bootstrap([0.2, 0.4, 0.6, 0.8], seed=7)
        assert est.ci_low <= est.value <= est.ci_high

    def test_identical_values_give_a_zero_width_interval(self):
        est = cluster_bootstrap([0.7] * 20, seed=7)
        assert est.ci_low == pytest.approx(0.7)
        assert est.ci_high == pytest.approx(0.7)

    def test_more_clusters_narrow_the_interval(self):
        rng = np.random.default_rng(3)
        sample = rng.random(400).tolist()
        narrow = cluster_bootstrap(sample, seed=1)
        wide = cluster_bootstrap(sample[:20], seed=1)
        assert (narrow.ci_high - narrow.ci_low) < (wide.ci_high - wide.ci_low)

    def test_is_reproducible_from_the_seed(self):
        sample = [0.1, 0.9, 0.3, 0.7, 0.5]
        assert cluster_bootstrap(sample, seed=11) == cluster_bootstrap(sample, seed=11)

    def test_empty_input_raises(self):
        with pytest.raises(ValueError):
            cluster_bootstrap([])


class TestPairedBootstrap:
    """A difference is only a result when its interval excludes zero."""

    def test_identical_agents_are_not_significant(self):
        runs_a = [_run(f"t{t}", i, i < 3, "a") for t in range(20) for i in range(5)]
        runs_b = [_run(f"t{t}", i, i < 3, "b") for t in range(20) for i in range(5)]
        result = paired_bootstrap(
            runs_a,
            runs_b,
            agent_a="a",
            agent_b="b",
            scorer=lambda s, n: s / n,
            metric="reward",
            n_resamples=2000,
            seed=1,
        )
        assert result.delta == pytest.approx(0.0)
        assert not result.significant
        assert "indistinguishable" in result.sentence()

    def test_a_large_consistent_gap_is_significant(self):
        runs_a = [_run(f"t{t}", i, True, "a") for t in range(20) for i in range(5)]
        runs_b = [_run(f"t{t}", i, False, "b") for t in range(20) for i in range(5)]
        result = paired_bootstrap(
            runs_a,
            runs_b,
            agent_a="a",
            agent_b="b",
            scorer=lambda s, n: s / n,
            metric="reward",
            n_resamples=2000,
            seed=1,
        )
        assert result.delta == pytest.approx(1.0)
        assert result.significant
        assert "beats" in result.sentence()

    def test_a_tiny_gap_on_few_tasks_is_not_significant(self):
        # One task of twenty differs. The interval must still contain zero.
        runs_a = [_run(f"t{t}", i, t == 0 or i < 3, "a") for t in range(20) for i in range(5)]
        runs_b = [_run(f"t{t}", i, i < 3, "b") for t in range(20) for i in range(5)]
        result = paired_bootstrap(
            runs_a,
            runs_b,
            agent_a="a",
            agent_b="b",
            scorer=lambda s, n: s / n,
            metric="reward",
            n_resamples=4000,
            seed=1,
        )
        assert result.delta > 0
        assert not result.significant

    def test_pairing_only_uses_shared_tasks(self):
        runs_a = [_run("shared", i, True, "a") for i in range(5)]
        runs_a += [_run("only-a", i, False, "a") for i in range(5)]
        runs_b = [_run("shared", i, False, "b") for i in range(5)]
        result = paired_bootstrap(
            runs_a,
            runs_b,
            agent_a="a",
            agent_b="b",
            scorer=lambda s, n: s / n,
            metric="reward",
            n_resamples=500,
            seed=1,
        )
        assert result.n_tasks == 1

    def test_no_shared_task_raises(self):
        with pytest.raises(ValueError, match="share no task"):
            paired_bootstrap(
                [_run("x", 0, True, "a")],
                [_run("y", 0, True, "b")],
                agent_a="a",
                agent_b="b",
                scorer=lambda s, n: s / n,
                metric="r",
            )


class TestAggregation:
    """Tallying and the curve."""

    def test_successes_by_task_counts_only_completed_runs(self):
        runs = [_run("t1", 0, True), _run("t1", 1, False)]
        pending = _run("t1", 2, True)
        pending.status = "errored"
        runs.append(pending)
        assert successes_by_task(runs) == {"t1": (1, 2)}

    def test_curve_stops_at_the_smallest_trial_count(self):
        runs = [_run("t1", i, True) for i in range(5)] + [_run("t2", 0, True)]
        curve = pass_hat_curve(runs, n_resamples=200)
        assert [k for k, _ in curve] == [1]

    def test_curve_is_empty_without_runs(self):
        assert pass_hat_curve([], n_resamples=100) == []
