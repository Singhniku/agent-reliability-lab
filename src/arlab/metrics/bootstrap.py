"""Paired bootstrap for comparing two agents on the same tasks.

Both agents run the same task suite, so the comparison is paired: resample
**tasks**, and for each resample compute both agents' scores on exactly that
set of tasks. Pairing removes the variance that comes from some tasks simply
being harder, which is most of it.

The rule this module exists to enforce: **a difference whose interval contains
zero is not a result.** :attr:`Comparison.significant` is false in that case and
every report draws it as undecided.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np

from arlab.metrics.passk import (
    CONFIDENCE,
    N_RESAMPLES,
    pass_hat_k_task,
    successes_by_task,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from arlab.records import Run

#: A per-task scorer: ``(successes, trials) -> score``.
TaskScorer = Callable[[int, int], float]


@dataclass(frozen=True)
class Comparison:
    """A paired difference between two agents.

    Attributes:
        a: The first agent's id.
        b: The second agent's id.
        metric: What was compared.
        value_a: ``a``'s point estimate.
        value_b: ``b``'s point estimate.
        delta: ``value_a - value_b``.
        ci_low / ci_high: Percentile interval for ``delta``.
        significant: Whether the interval excludes zero.
        n_tasks: Tasks both agents attempted.
        n_resamples: Bootstrap resamples used.
    """

    a: str
    b: str
    metric: str
    value_a: float
    value_b: float
    delta: float
    ci_low: float
    ci_high: float
    significant: bool
    n_tasks: int
    n_resamples: int
    method: str = "paired_bootstrap"

    def to_json(self) -> dict[str, Any]:
        """Return the comparison as a JSON-serialisable dict."""
        return {
            "a": self.a,
            "b": self.b,
            "metric": self.metric,
            "value_a": round(self.value_a, 4),
            "value_b": round(self.value_b, 4),
            "delta": round(self.delta, 4),
            "ci_low": round(self.ci_low, 4),
            "ci_high": round(self.ci_high, 4),
            "significant": self.significant,
            "n_tasks": self.n_tasks,
            "n_resamples": self.n_resamples,
            "method": self.method,
        }

    def sentence(self) -> str:
        """Return a one-line description that refuses to overclaim."""
        if not self.significant:
            return (
                f"{self.a} and {self.b} are indistinguishable on {self.metric}: "
                f"{self.delta:+.3f} [{self.ci_low:+.3f}, {self.ci_high:+.3f}], "
                f"interval includes zero."
            )
        # Quote the interval in the winner's direction, so the sign of the
        # bound always agrees with the sign of the claim.
        if self.delta > 0:
            better, worse = self.a, self.b
            low, high = self.ci_low, self.ci_high
        else:
            better, worse = self.b, self.a
            low, high = -self.ci_high, -self.ci_low
        return (
            f"{better} beats {worse} on {self.metric} by {abs(self.delta):.3f} "
            f"[{low:+.3f}, {high:+.3f}]."
        )


def paired_bootstrap(
    runs_a: list[Run],
    runs_b: list[Run],
    *,
    agent_a: str,
    agent_b: str,
    scorer: TaskScorer,
    metric: str,
    n_resamples: int = N_RESAMPLES,
    confidence: float = CONFIDENCE,
    seed: int = 0,
) -> Comparison:
    """Compare two agents on the tasks they both attempted.

    Args:
        runs_a: Agent A's completed runs.
        runs_b: Agent B's completed runs.
        agent_a: Agent A's id, for the label.
        agent_b: Agent B's id.
        scorer: Per-task score from ``(successes, trials)``.
        metric: Name of the metric being compared.
        n_resamples: Bootstrap resamples.
        confidence: Interval width.
        seed: RNG seed.

    Raises:
        ValueError: If the two sets of runs share no task.
    """
    tally_a = successes_by_task(runs_a)
    tally_b = successes_by_task(runs_b)
    shared = sorted(set(tally_a) & set(tally_b))
    if not shared:
        raise ValueError("the two agents share no task; nothing to pair on")

    scores_a = np.array([scorer(*tally_a[t]) for t in shared], dtype=float)
    scores_b = np.array([scorer(*tally_b[t]) for t in shared], dtype=float)
    diff = scores_a - scores_b
    point = float(diff.mean())

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(shared), size=(n_resamples, len(shared)))
    deltas = diff[idx].mean(axis=1)
    alpha = (1.0 - confidence) / 2.0
    low, high = (float(x) for x in np.quantile(deltas, [alpha, 1.0 - alpha]))

    return Comparison(
        a=agent_a,
        b=agent_b,
        metric=metric,
        value_a=float(scores_a.mean()),
        value_b=float(scores_b.mean()),
        delta=point,
        ci_low=low,
        ci_high=high,
        significant=low > 0 or high < 0,
        n_tasks=len(shared),
        n_resamples=n_resamples,
    )


def compare_pass_hat(
    runs_a: list[Run],
    runs_b: list[Run],
    *,
    agent_a: str,
    agent_b: str,
    k: int = 1,
    **kwargs: Any,
) -> Comparison:
    """Compare two agents on ``pass^k``."""
    return paired_bootstrap(
        runs_a,
        runs_b,
        agent_a=agent_a,
        agent_b=agent_b,
        scorer=lambda s, n: pass_hat_k_task(s, n, k),
        metric=f"pass_hat_{k}",
        **kwargs,
    )
