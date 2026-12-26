r"""Reliability metrics: ``pass^k`` and ``pass@k``, with clustered intervals.

Single-run accuracy is the wrong number for an agent anyone has to rely on. An
agent that succeeds 80% of the time is not 80% reliable on a task you need done
five times running.

tau-bench's definitions, read at arxiv.org/abs/2406.12045 on 2026-12-26:

    "pass^k (pass hat k), defined as the chance that all k i.i.d. task trials
    are successful, averaged across tasks"

With ``n`` trials of a task of which ``c`` succeed, the unbiased estimates are

.. math::

    \mathrm{pass}^k = \mathbb{E}_{task}\left[\binom{c}{k} / \binom{n}{k}\right],
    \qquad
    \mathrm{pass@}k = 1 - \mathbb{E}_{task}\left[\binom{n-c}{k} / \binom{n}{k}\right].

Intervals are **clustered by task**: trials of the same task are not
independent, so the bootstrap resamples tasks, not runs. Treating 465 runs as
465 independent samples would give intervals that are far too narrow, which is
exactly the mistake these metrics exist to avoid.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from math import comb
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:  # pragma: no cover - typing only
    from arlab.records import Run

#: Default bootstrap resamples. 10,000 is enough for a stable 95% interval.
N_RESAMPLES = 10_000
#: Default interval width.
CONFIDENCE = 0.95


@dataclass(frozen=True)
class Estimate:
    """A point estimate with a confidence interval.

    Attributes:
        value: The point estimate.
        ci_low: Lower bound.
        ci_high: Upper bound.
        n_clusters: How many tasks the estimate averages over.
        method: How the interval was produced.
    """

    value: float
    ci_low: float
    ci_high: float
    n_clusters: int
    method: str = "cluster_bootstrap"

    @property
    def excludes_zero(self) -> bool:
        """Whether the interval lies entirely above or below zero."""
        return self.ci_low > 0 or self.ci_high < 0

    def to_json(self) -> dict[str, float | int | str]:
        """Return the estimate as a JSON-serialisable dict."""
        return {
            "value": round(self.value, 4),
            "ci_low": round(self.ci_low, 4),
            "ci_high": round(self.ci_high, 4),
            "n_clusters": self.n_clusters,
            "method": self.method,
        }


def pass_hat_k_task(successes: int, trials: int, k: int) -> float:
    """Return the unbiased ``pass^k`` estimate for one task.

    The probability that ``k`` trials drawn without replacement from this task's
    ``trials`` outcomes are all successes.

    Args:
        successes: Trials that scored reward 1.
        trials: Trials run.
        k: How many consecutive successes are required.

    Raises:
        ValueError: If ``k`` is not in ``1..trials``, or ``successes`` is out of
            range. ``pass^k`` is undefined when ``k`` exceeds the trials run,
            and silently returning 0 there would understate reliability.
    """
    _validate(successes, trials, k)
    return comb(successes, k) / comb(trials, k)


def pass_at_k_task(successes: int, trials: int, k: int) -> float:
    """Return the unbiased ``pass@k`` estimate for one task.

    The probability that at least one of ``k`` trials is a success.

    Raises:
        ValueError: Same conditions as :func:`pass_hat_k_task`.
    """
    _validate(successes, trials, k)
    return 1.0 - comb(trials - successes, k) / comb(trials, k)


def _validate(successes: int, trials: int, k: int) -> None:
    if trials <= 0:
        raise ValueError("trials must be positive")
    if not 0 <= successes <= trials:
        raise ValueError(f"successes {successes} outside 0..{trials}")
    if not 1 <= k <= trials:
        raise ValueError(f"k={k} undefined for {trials} trials; need 1 <= k <= {trials}")


def successes_by_task(runs: list[Run]) -> dict[str, tuple[int, int]]:
    """Return ``task_id -> (successes, trials)`` over completed runs."""
    tally: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for run in runs:
        if run.status != "completed":
            continue
        tally[run.task_id][0] += int(run.success)
        tally[run.task_id][1] += 1
    return {task: (s, n) for task, (s, n) in tally.items()}


def cluster_bootstrap(
    per_task: list[float],
    *,
    n_resamples: int = N_RESAMPLES,
    confidence: float = CONFIDENCE,
    seed: int = 0,
) -> Estimate:
    """Return the mean of ``per_task`` with a percentile bootstrap interval.

    Each element is one task's score, so resampling the list with replacement is
    a cluster bootstrap over tasks.

    Args:
        per_task: One value per task.
        n_resamples: Bootstrap resamples.
        confidence: Interval width, e.g. 0.95.
        seed: RNG seed, so an interval is reproducible.

    Raises:
        ValueError: If ``per_task`` is empty.
    """
    if not per_task:
        raise ValueError("no tasks to average over")
    values = np.asarray(per_task, dtype=float)
    point = float(values.mean())
    if len(values) == 1:
        return Estimate(point, point, point, 1, "single_cluster")
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(values), size=(n_resamples, len(values)))
    means = values[idx].mean(axis=1)
    alpha = (1.0 - confidence) / 2.0
    low, high = np.quantile(means, [alpha, 1.0 - alpha])
    return Estimate(point, float(low), float(high), len(values))


def pass_hat_curve(
    runs: list[Run],
    ks: list[int] | None = None,
    *,
    n_resamples: int = N_RESAMPLES,
    seed: int = 0,
) -> list[tuple[int, Estimate]]:
    """Return ``[(k, estimate)]`` for ``pass^k`` over the tasks in ``runs``.

    ``k`` values above the smallest trial count any task has are dropped, since
    the metric is undefined there.
    """
    tally = successes_by_task(runs)
    if not tally:
        return []
    min_trials = min(n for _, n in tally.values())
    ks = ks or list(range(1, min_trials + 1))
    out: list[tuple[int, Estimate]] = []
    for k in ks:
        if k > min_trials:
            continue
        per_task = [pass_hat_k_task(s, n, k) for s, n in tally.values()]
        out.append((k, cluster_bootstrap(per_task, n_resamples=n_resamples, seed=seed + k)))
    return out


def pass_at_curve(
    runs: list[Run],
    ks: list[int] | None = None,
    *,
    n_resamples: int = N_RESAMPLES,
    seed: int = 0,
) -> list[tuple[int, Estimate]]:
    """Return ``[(k, estimate)]`` for ``pass@k`` over the tasks in ``runs``."""
    tally = successes_by_task(runs)
    if not tally:
        return []
    min_trials = min(n for _, n in tally.values())
    ks = ks or list(range(1, min_trials + 1))
    out: list[tuple[int, Estimate]] = []
    for k in ks:
        if k > min_trials:
            continue
        per_task = [pass_at_k_task(s, n, k) for s, n in tally.values()]
        out.append((k, cluster_bootstrap(per_task, n_resamples=n_resamples, seed=seed + k)))
    return out
