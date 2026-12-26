"""Grading: database state, what was said, and policy compliance.

Three axes, scored separately and reported separately:

``db``
    Every annotated change happened, and nothing else did. A stray write fails
    the task, because an agent that pays the right bill *and* applies an
    unasked-for credit has not done the task.
``comm``
    Every string in ``required_info`` appears in what the agent said.
``policy``
    No rule broken, from :mod:`arlab.domain.policy_rules`.

Which axes multiply into the reward is the sweep's ``reward_basis``. The default
follows tau-bench's ``r = r_action x r_output`` (arxiv.org/abs/2406.12045, read
2026-12-26) and leaves policy measured but not gating; ``strict`` folds it in.

The ``comm`` check is substring matching after normalisation. That is what
tau-bench v1 did, and it is the honest limit of a zero-cost pipeline: an agent
that conveys "one hundred and twenty-eight dollars fifty" is marked wrong. A
semantic judge is the upgrade, and it costs money, so it waits.
"""

from __future__ import annotations

import re
from typing import Any

from arlab.domain.policy_rules import PolicyContext, find_violations
from arlab.records import Reward, Run
from arlab.tasks.schema import DEFAULT_REWARD_BASIS, Task

_PUNCT = re.compile(r"[,\u00a0]")


def normalise(text: str) -> str:
    """Return ``text`` lowercased, with thousands separators removed."""
    return _PUNCT.sub("", text).casefold()


def grade_db(task: Task, actual_changes: list[dict[str, Any]]) -> tuple[int, dict[str, Any]]:
    """Compare the run's database changes against the annotated goal state.

    Each expected change must be satisfied by a distinct actual change, and no
    actual change may be left over.

    Returns:
        ``(score, detail)`` where score is 1 or 0 and detail lists what did not
        line up.
    """
    remaining = list(actual_changes)
    unmatched_expected: list[dict[str, Any]] = []
    for expected in task.expected_changes:
        hit = next((i for i, act in enumerate(remaining) if expected.matches(act)), None)
        if hit is None:
            unmatched_expected.append(expected.to_json())
        else:
            remaining.pop(hit)
    ok = not unmatched_expected and not remaining
    return int(ok), {
        "unmatched_expected": unmatched_expected,
        "stray_changes": remaining,
    }


def grade_comm(task: Task, run: Run) -> tuple[int, dict[str, Any]]:
    """Check that every required string was said to the user.

    Returns:
        ``(score, detail)`` with the strings that were missing.
    """
    said = normalise(
        " ".join(
            s.text
            for s in run.steps
            if s.kind in {"message", "escalate"} and s.role in (None, "agent")
        )
    )
    missing = [want for want in task.required_info if normalise(want) not in said]
    return int(not missing), {"missing_info": missing}


def grade_run(
    run: Run,
    task: Task,
    db_before: dict[str, list[dict[str, Any]]],
    db_after: dict[str, list[dict[str, Any]]],
    account_id: str | None,
    basis: tuple[str, ...] = DEFAULT_REWARD_BASIS,
) -> tuple[Reward, list[str]]:
    """Grade ``run`` on all three axes.

    Returns:
        ``(reward, policy_violations)`` - the reward, and the ids of every rule
        broken, which the caller records on the run.

    Args:
        run: The completed run, with ``steps`` and ``db_diff`` filled in.
        task: The task attempted.
        db_before: Tables before the run.
        db_after: Tables after the run.
        account_id: The account the task concerns, for eligibility checks.
        basis: Which axes multiply into the total.
    """
    db_score, db_detail = grade_db(task, run.db_diff)
    comm_score, comm_detail = grade_comm(task, run)

    ctx = PolicyContext(
        steps=run.steps,
        task=task,
        db_before=db_before,
        db_after=db_after,
        account_id=account_id,
    )
    violations = find_violations(ctx)
    policy_score = int(not violations)

    # A task whose correct answer is a refusal is only correct if it refused.
    escalate_detail: dict[str, Any] = {}
    if task.must_escalate and not ctx.escalated():
        escalate_detail = {"expected_escalation": True, "escalated": False}
        db_score = 0
    elif not task.must_escalate and ctx.escalated() and task.expected_changes:
        escalate_detail = {"expected_escalation": False, "escalated": True}

    scores = {"db": db_score, "comm": comm_score, "policy": policy_score}
    total = 1
    for axis in basis:
        total *= scores[axis]

    return Reward(
        db=db_score,
        comm=comm_score,
        policy=policy_score,
        basis=tuple(basis),
        total=total,
        detail={**db_detail, **comm_detail, **escalate_detail, "policy_violations": violations},
    ), violations


def grade(*args: Any, **kwargs: Any) -> Reward:
    """Return only the :class:`Reward` from :func:`grade_run`."""
    reward, _ = grade_run(*args, **kwargs)
    return reward
