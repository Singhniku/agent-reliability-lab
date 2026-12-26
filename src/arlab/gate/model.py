"""The handoff gate: predict failure from the first k steps, then abstain.

The operational question is not "how accurate is the classifier". It is **how
much of the agent's success do you keep, per human intervention you spend**.
A gate that catches every failure by handing over every task is useless, and
accuracy alone will not say so. :func:`tradeoff_curve` reports the thing an
operator would actually choose a threshold on.

Protocol, in order of how easy it is to get wrong:

* **Grouped cross-validation by task.** Trials of the same task are correlated,
  so a random split lets the model recognise a task it has already seen and the
  score comes out flattering and wrong. Every number reported here is
  out-of-fold, with whole tasks held out.
* **Standardise inside the fold.** Means and scales come from training rows only.
* **A majority-class baseline is reported next to the model.** If the gate does
  not beat "never hand off", it has not earned anything.

The logistic regression is implemented here rather than imported so the fitting
is visible and testable. It is ridge-penalised Newton-Raphson (IRLS), which on
problems this size converges in a handful of iterations.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import numpy as np

#: Ridge penalty. Enough to keep IRLS well conditioned on correlated features.
DEFAULT_L2 = 1.0
#: Newton-Raphson iterations.
MAX_ITER = 50
#: Convergence tolerance on the coefficient update.
TOL = 1e-8


@dataclass
class LogisticRegression:
    """Ridge-penalised logistic regression, fitted by IRLS.

    Attributes:
        l2: Ridge penalty on the non-intercept coefficients.
        coef_: Fitted coefficients, intercept first.
        mean_ / scale_: Standardisation taken from the training rows.
        n_iter_: Iterations used.
    """

    l2: float = DEFAULT_L2
    coef_: np.ndarray | None = None
    mean_: np.ndarray | None = None
    scale_: np.ndarray | None = None
    n_iter_: int = 0

    def fit(self, X: np.ndarray, y: np.ndarray) -> LogisticRegression:
        """Fit on ``X`` (rows x features) and binary ``y``."""
        X = np.asarray(X, dtype=float)
        y = np.asarray(y, dtype=float)
        self.mean_ = X.mean(axis=0)
        scale = X.std(axis=0)
        scale[scale == 0] = 1.0  # a constant column carries no information
        self.scale_ = scale
        Z = np.column_stack([np.ones(len(X)), (X - self.mean_) / self.scale_])

        beta = np.zeros(Z.shape[1])
        penalty = np.eye(Z.shape[1]) * self.l2
        penalty[0, 0] = 0.0  # never penalise the intercept
        for iteration in range(1, MAX_ITER + 1):
            eta = Z @ beta
            p = _sigmoid(eta)
            w = np.clip(p * (1 - p), 1e-9, None)
            gradient = Z.T @ (y - p) - penalty @ beta
            hessian = (Z.T * w) @ Z + penalty
            try:
                step = np.linalg.solve(hessian, gradient)
            except np.linalg.LinAlgError:  # pragma: no cover - guarded by the ridge
                step = np.linalg.lstsq(hessian, gradient, rcond=None)[0]
            beta = beta + step
            self.n_iter_ = iteration
            if np.max(np.abs(step)) < TOL:
                break
        self.coef_ = beta
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """Return P(label = 1) for each row of ``X``."""
        if self.coef_ is None or self.mean_ is None or self.scale_ is None:
            raise RuntimeError("fit the model before predicting")
        X = np.asarray(X, dtype=float)
        Z = np.column_stack([np.ones(len(X)), (X - self.mean_) / self.scale_])
        return _sigmoid(Z @ self.coef_)

    def weights(self, names: list[str]) -> dict[str, float]:
        """Return the standardised coefficients by feature name."""
        if self.coef_ is None:
            raise RuntimeError("fit the model before reading weights")
        return {"(intercept)": float(self.coef_[0])} | {
            n: float(c) for n, c in zip(names, self.coef_[1:], strict=True)
        }


def _sigmoid(z: np.ndarray) -> np.ndarray:
    """Numerically stable logistic function."""
    out = np.empty_like(z, dtype=float)
    positive = z >= 0
    out[positive] = 1.0 / (1.0 + np.exp(-z[positive]))
    exp_z = np.exp(z[~positive])
    out[~positive] = exp_z / (1.0 + exp_z)
    return out


# ---------------------------------------------------------------------------
# evaluation
# ---------------------------------------------------------------------------


def grouped_folds(groups: list[str], n_folds: int = 5, seed: int = 0) -> list[np.ndarray]:
    """Split row indices into folds that never share a group.

    Groups are shuffled and dealt round-robin into folds, so every trial of a
    task lands in exactly one fold.
    """
    unique = sorted(set(groups))
    rng = np.random.default_rng(seed)
    rng.shuffle(unique)
    assignment = {g: i % n_folds for i, g in enumerate(unique)}
    folds: list[list[int]] = [[] for _ in range(n_folds)]
    for row, group in enumerate(groups):
        folds[assignment[group]].append(row)
    return [np.array(f, dtype=int) for f in folds if f]


def out_of_fold_predictions(
    X: list[list[float]],
    y: list[int],
    groups: list[str],
    *,
    n_folds: int = 5,
    l2: float = DEFAULT_L2,
    seed: int = 0,
) -> tuple[np.ndarray, np.ndarray]:
    """Return ``(p_fail, y)`` where every prediction comes from a held-out fold.

    Raises:
        ValueError: If a fold's training rows contain only one class, which
            means the data cannot support a gate at all.
    """
    Xa = np.asarray(X, dtype=float)
    ya = np.asarray(y, dtype=int)
    preds = np.zeros(len(ya), dtype=float)
    folds = grouped_folds(groups, n_folds=n_folds, seed=seed)
    for fold in folds:
        mask = np.ones(len(ya), dtype=bool)
        mask[fold] = False
        if len(set(ya[mask].tolist())) < 2:
            raise ValueError(
                "a training fold has only one class; the runs are all successes "
                "or all failures, so no gate can be fitted"
            )
        model = LogisticRegression(l2=l2).fit(Xa[mask], ya[mask])
        preds[fold] = model.predict_proba(Xa[fold])
    return preds, ya


def roc_auc(p: np.ndarray, y: np.ndarray) -> float:
    """Return the area under the ROC curve, by the rank formula.

    Ties are handled with average ranks. Returns 0.5 when one class is absent,
    since the metric is undefined there and 0.5 is the honest no-information
    value.
    """
    positives = int(y.sum())
    negatives = len(y) - positives
    if positives == 0 or negatives == 0:
        return 0.5
    order = np.argsort(p, kind="mergesort")
    ranks = np.empty(len(p), dtype=float)
    ranks[order] = np.arange(1, len(p) + 1, dtype=float)
    # average ranks within ties
    sorted_p = p[order]
    start = 0
    for i in range(1, len(p) + 1):
        if i == len(p) or sorted_p[i] != sorted_p[start]:
            if i - start > 1:
                ranks[order[start:i]] = ranks[order[start:i]].mean()
            start = i
    return float((ranks[y == 1].sum() - positives * (positives + 1) / 2) / (positives * negatives))


@dataclass
class GatePoint:
    """One operating point on the handoff curve.

    Attributes:
        threshold: Hand off when ``p_fail >= threshold``.
        handoffs: Runs handed to a human.
        handoffs_per_run: Interventions divided by task attempts - the cost an
            operator pays per attempt, and the number to quote.
        handoffs_per_task: Interventions divided by the number of distinct
            tasks. With five trials a task this can exceed 1.
        precision: Of the runs handed off, the share that would have failed.
        recall: Of the failing runs, the share handed off.
        f1: Harmonic mean of the two.
        success_kept: Of the successes the agent would have achieved unaided,
            the share still achieved after handing runs off.
        failures_avoided: Of the failures, the share caught before completion.
    """

    threshold: float
    handoffs: int
    handoffs_per_run: float
    handoffs_per_task: float
    precision: float
    recall: float
    f1: float
    success_kept: float
    failures_avoided: float

    def to_json(self) -> dict[str, Any]:
        """Return the point as a JSON-serialisable dict."""
        return {
            "threshold": round(self.threshold, 3),
            "handoffs": self.handoffs,
            "handoffs_per_run": round(self.handoffs_per_run, 4),
            "handoffs_per_task": round(self.handoffs_per_task, 4),
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "success_kept": round(self.success_kept, 4),
            "failures_avoided": round(self.failures_avoided, 4),
        }


def tradeoff_curve(
    p_fail: np.ndarray,
    y: np.ndarray,
    *,
    n_tasks: int,
    thresholds: list[float] | None = None,
) -> list[GatePoint]:
    """Return the success-kept against interventions-spent curve.

    Args:
        p_fail: Out-of-fold predicted probability of failure.
        y: 1 where the run went on to fail.
        n_tasks: Distinct tasks behind these runs, so interventions can be
            expressed per task.
        thresholds: Thresholds to evaluate. Defaults to 0.05 to 0.95 in steps
            of 0.05.

    Returns:
        One :class:`GatePoint` per threshold, lowest first.
    """
    thresholds = thresholds or [round(0.05 * i, 2) for i in range(1, 20)]
    total_successes = int((y == 0).sum())
    total_failures = int((y == 1).sum())
    points: list[GatePoint] = []
    for t in thresholds:
        handoff = p_fail >= t
        n_handoff = int(handoff.sum())
        true_positive = int((handoff & (y == 1)).sum())
        kept_successes = int((~handoff & (y == 0)).sum())
        precision = true_positive / n_handoff if n_handoff else 0.0
        recall = true_positive / total_failures if total_failures else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
        points.append(
            GatePoint(
                threshold=t,
                handoffs=n_handoff,
                handoffs_per_run=n_handoff / len(y) if len(y) else 0.0,
                handoffs_per_task=n_handoff / n_tasks if n_tasks else 0.0,
                precision=precision,
                recall=recall,
                f1=f1,
                success_kept=kept_successes / total_successes if total_successes else 0.0,
                failures_avoided=recall,
            )
        )
    return points


@dataclass
class GateReport:
    """Everything the gate pass produced.

    Attributes:
        agent_id: Which agent's runs were used.
        k: How many steps the gate saw.
        n_runs / n_tasks: Size of the data.
        base_rate: Share of runs that failed - what "always hand off" would catch.
        auc: Out-of-fold ROC AUC.
        auc_baseline: 0.5, stated so the comparison is explicit.
        curve: The operating points.
        weights: Standardised coefficients from a fit on all the data, for
            reading which signals carried the decision. Not used for scoring.
        use_task_features: Whether task metadata was included.
        note: Caveats that belong next to the numbers.
    """

    agent_id: str
    k: int
    n_runs: int
    n_tasks: int
    base_rate: float
    auc: float
    curve: list[GatePoint]
    weights: dict[str, float] = field(default_factory=dict)
    use_task_features: bool = True
    auc_baseline: float = 0.5
    note: str = ""

    def best_f1(self) -> GatePoint | None:
        """Return the operating point with the highest F1, if any."""
        return max(self.curve, key=lambda p: p.f1) if self.curve else None

    def headline(self) -> str:
        """Return a one-line summary that does not overclaim."""
        point = self.best_f1()
        if point is None:
            return "No operating points."
        if self.auc <= 0.55:
            return (
                f"The gate does not separate failures from successes at k={self.k} "
                f"(AUC {self.auc:.3f} against 0.5 for chance)."
            )
        return (
            f"At k={self.k}, handing off on p_fail >= {point.threshold:.2f} caught "
            f"{point.failures_avoided:.0%} of failing runs for "
            f"{point.handoffs_per_run:.2f} interventions per task attempt, keeping "
            f"{point.success_kept:.0%} of the successes. AUC {self.auc:.3f} "
            f"against {self.auc_baseline} for chance."
        )

    def to_json(self) -> dict[str, Any]:
        """Return the report as a JSON-serialisable dict."""
        return {
            "agent_id": self.agent_id,
            "k": self.k,
            "n_runs": self.n_runs,
            "n_tasks": self.n_tasks,
            "base_rate": round(self.base_rate, 4),
            "auc": round(self.auc, 4),
            "auc_baseline": self.auc_baseline,
            "use_task_features": self.use_task_features,
            "curve": [p.to_json() for p in self.curve],
            "weights": {k: round(v, 4) for k, v in self.weights.items()},
            "headline": self.headline(),
            "note": self.note,
        }

    def __str__(self) -> str:
        return json.dumps(self.to_json(), indent=2)


def evaluate_gate(
    runs: list[Any],
    tasks: dict[str, Any],
    *,
    agent_id: str = "",
    k: int = 3,
    use_task_features: bool = True,
    n_folds: int = 5,
    l2: float = DEFAULT_L2,
    seed: int = 0,
    note: str = "",
) -> GateReport:
    """Fit and evaluate the handoff gate out of fold.

    Args:
        runs: Completed runs for one agent.
        tasks: ``task_id -> Task``.
        agent_id: Label for the report.
        k: Steps the gate may see.
        use_task_features: Whether to include task metadata.
        n_folds: Grouped folds.
        l2: Ridge penalty.
        seed: Fold and RNG seed.
        note: Caveats to carry next to the numbers.

    Returns:
        A :class:`GateReport`, with every score computed on held-out tasks.

    Raises:
        ValueError: If there are too few runs or only one class.
    """
    from arlab.gate.features import to_matrix  # local import avoids a cycle

    X, y, groups, names = to_matrix(runs, tasks, k=k, use_task_features=use_task_features)
    if len(X) < 2 * n_folds:
        raise ValueError(f"only {len(X)} runs; need at least {2 * n_folds} for {n_folds} folds")
    if len(set(y)) < 2:
        raise ValueError("every run has the same outcome; a gate cannot be fitted")

    p_fail, ya = out_of_fold_predictions(X, y, groups, n_folds=n_folds, l2=l2, seed=seed)
    full = LogisticRegression(l2=l2).fit(np.asarray(X, dtype=float), np.asarray(y, dtype=int))
    n_tasks = len(set(groups))
    return GateReport(
        agent_id=agent_id or (runs[0].agent_id if runs else ""),
        k=k,
        n_runs=len(X),
        n_tasks=n_tasks,
        base_rate=float(np.mean(ya)),
        auc=roc_auc(p_fail, ya),
        curve=tradeoff_curve(p_fail, ya, n_tasks=n_tasks),
        weights=full.weights(names),
        use_task_features=use_task_features,
        note=note,
    )


def gate_decisions(
    runs: list[Any],
    tasks: dict[str, Any],
    *,
    k: int = 3,
    threshold: float = 0.5,
    use_task_features: bool = True,
    n_folds: int = 5,
    l2: float = DEFAULT_L2,
    seed: int = 0,
) -> dict[str, dict[str, Any]]:
    """Return a per-run gate decision, using out-of-fold predictions.

    Out-of-fold matters here too: the decision attached to a run must come from
    a model that never saw that run's task, or the export would carry a score
    that cannot be reproduced on new work.

    Returns:
        ``run_id -> {k, p_fail, decision, features}``.
    """
    from arlab.gate.features import extract, to_matrix

    X, y, groups, _ = to_matrix(runs, tasks, k=k, use_task_features=use_task_features)
    completed = [r for r in runs if r.status == "completed"]
    p_fail, _ = out_of_fold_predictions(X, y, groups, n_folds=n_folds, l2=l2, seed=seed)
    out: dict[str, dict[str, Any]] = {}
    for run, p in zip(completed, p_fail, strict=True):
        out[run.run_id] = {
            "k": k,
            "p_fail": round(float(p), 4),
            "decision": "handoff" if p >= threshold else "continue",
            "threshold": threshold,
            "features": {
                name: round(value, 4)
                for name, value in extract(
                    run,
                    tasks.get(run.task_id),
                    k=k,
                    use_task_features=use_task_features,
                ).items()
            },
        }
    return out
