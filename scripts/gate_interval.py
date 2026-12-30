"""Put an interval on the gate's AUC.

A score computed from a few dozen right answers moves a lot with which tasks
happen to be in the suite. This resamples whole tasks and reports the range, so
that "better than chance" is only said when the range stays above 0.5::

    PYTHONPATH=src python scripts/gate_interval.py --db runs/local.sqlite3

The out-of-fold predictions are computed once, then resampled. The model is not
refitted inside each resample, so the range is, if anything, slightly narrow.
"""

from __future__ import annotations

import argparse
from collections import defaultdict

import numpy as np

from arlab.gate.features import to_matrix
from arlab.gate.model import out_of_fold_predictions, roc_auc
from arlab.harness.store import RunStore
from arlab.tasks.suite import build_suite

RESAMPLES = 10_000
SEED = 0


def auc_interval(p: np.ndarray, y: np.ndarray, groups: list[str]) -> tuple[float, float]:
    """Return the 95% range of the AUC over resamples of whole tasks."""
    rows: dict[str, list[int]] = defaultdict(list)
    for index, group in enumerate(groups):
        rows[group].append(index)
    blocks = [np.array(rows[g]) for g in sorted(rows)]
    rng = np.random.default_rng(SEED)
    scores = []
    for _ in range(RESAMPLES):
        picked = rng.integers(0, len(blocks), len(blocks))
        index = np.concatenate([blocks[i] for i in picked])
        scores.append(roc_auc(p[index], y[index]))
    low, high = np.percentile(scores, [2.5, 97.5])
    return float(low), float(high)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default="runs/local.sqlite3", help="a finished run store")
    args = parser.parse_args()

    tasks = {t.task_id: t for t in build_suite()}
    by_agent = defaultdict(list)
    with RunStore(args.db) as store:
        for run in store.load_runs():
            by_agent[run.agent_id].append(run)

    print(f"{'agent':<22} {'k':>2}  {'signals':<12} {'right':>5}  AUC [95% range]")
    for agent, runs in sorted(by_agent.items()):
        for k in (3, 5):
            for with_task in (False, True):
                X, y, groups, _ = to_matrix(runs, tasks, k=k, use_task_features=with_task)
                p, truth = out_of_fold_predictions(X, y, groups)
                low, high = auc_interval(p, truth, groups)
                signals = "trace + task" if with_task else "trace only"
                right = int((truth == 0).sum())
                print(
                    f"{agent:<22} {k:>2}  {signals:<12} {right:>5}  "
                    f"{roc_auc(p, truth):.3f} [{low:.3f}, {high:.3f}]"
                )


if __name__ == "__main__":
    main()
