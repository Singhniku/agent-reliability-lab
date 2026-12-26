"""Assemble the ``metrics`` block of a trace export.

One place builds the numbers, so the CLI, the README table and the console all
read the same thing and cannot drift apart.
"""

from __future__ import annotations

from itertools import combinations
from typing import TYPE_CHECKING, Any

from arlab.metrics.bootstrap import compare_pass_hat
from arlab.metrics.passk import (
    N_RESAMPLES,
    cluster_bootstrap,
    pass_at_curve,
    pass_hat_curve,
    successes_by_task,
)
from arlab.taxonomy.classify import distribution

if TYPE_CHECKING:  # pragma: no cover - typing only
    from arlab.gate.model import GateReport
    from arlab.records import Run


def by_agent(
    runs_by_agent: dict[str, list[Run]], *, n_resamples: int = N_RESAMPLES, seed: int = 0
) -> list[dict[str, Any]]:
    """Return one reliability block per agent."""
    out: list[dict[str, Any]] = []
    for agent_id, runs in sorted(runs_by_agent.items()):
        tally = successes_by_task(runs)
        if not tally:
            continue
        reward = cluster_bootstrap(
            [s / n for s, n in tally.values()], n_resamples=n_resamples, seed=seed
        )
        out.append(
            {
                "agent_id": agent_id,
                "n_tasks": len(tally),
                "n_runs": sum(n for _, n in tally.values()),
                "trials_per_task": min(n for _, n in tally.values()),
                "reward_mean": round(reward.value, 4),
                "reward_ci": [round(reward.ci_low, 4), round(reward.ci_high, 4)],
                "pass_hat": [
                    {"k": k, **{m: v for m, v in est.to_json().items() if m != "method"}}
                    for k, est in pass_hat_curve(runs, n_resamples=n_resamples, seed=seed)
                ],
                "pass_at": [
                    {"k": k, **{m: v for m, v in est.to_json().items() if m != "method"}}
                    for k, est in pass_at_curve(runs, n_resamples=n_resamples, seed=seed)
                ],
                "policy_clean_rate": round(
                    sum(1 for r in runs if not r.policy_violations) / len(runs), 4
                ),
            }
        )
    return out


def comparisons(
    runs_by_agent: dict[str, list[Run]],
    *,
    ks: tuple[int, ...] = (1, 3),
    n_resamples: int = N_RESAMPLES,
    seed: int = 0,
) -> list[dict[str, Any]]:
    """Return every pairwise paired-bootstrap comparison."""
    out: list[dict[str, Any]] = []
    for a, b in combinations(sorted(runs_by_agent), 2):
        for k in ks:
            try:
                comparison = compare_pass_hat(
                    runs_by_agent[a],
                    runs_by_agent[b],
                    agent_a=a,
                    agent_b=b,
                    k=k,
                    n_resamples=n_resamples,
                    seed=seed,
                )
            except ValueError:
                continue
            out.append({**comparison.to_json(), "sentence": comparison.sentence()})
    return out


def build_metrics(
    runs_by_agent: dict[str, list[Run]],
    gate_reports: list[GateReport] | None = None,
    *,
    n_resamples: int = N_RESAMPLES,
    seed: int = 0,
) -> dict[str, Any]:
    """Return the full ``metrics`` block for an export."""
    gate_curve: list[dict[str, Any]] = []
    for report in gate_reports or []:
        for point in report.curve:
            gate_curve.append({"agent_id": report.agent_id, "k": report.k, **point.to_json()})
    return {
        "by_agent": by_agent(runs_by_agent, n_resamples=n_resamples, seed=seed),
        "comparisons": comparisons(runs_by_agent, n_resamples=n_resamples, seed=seed),
        "failure_distribution": [
            {"agent_id": agent_id, **row}
            for agent_id, runs in sorted(runs_by_agent.items())
            for row in distribution(runs)
        ],
        "gate_curve": gate_curve,
        "gate_reports": [r.to_json() for r in gate_reports or []],
    }
