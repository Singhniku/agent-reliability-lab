"""Failure taxonomy: what went wrong, read off the trace.

The labels below started as candidates and were kept only if real traces
produced them. ``lab taxonomy`` prints the observed distribution together with
the **unclassified rate** - failing runs no label fitted. That number is the
honest measure of whether the taxonomy covers the behaviour, and it is reported
rather than hidden.

A run can carry several labels. They are not mutually exclusive, and pretending
they were would lose information: an agent that skipped authentication *and*
looped did both.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from arlab.domain.tools import WRITE_TOOLS

if TYPE_CHECKING:  # pragma: no cover - typing only
    from arlab.records import Run
    from arlab.tasks.schema import Task

#: Which table each write tool touches, used to tell a wrong tool from wrong
#: arguments.
TOOL_TABLE: dict[str, str] = {
    "make_payment": "payments",
    "apply_credit": "credits",
    "create_payment_plan": "payment_plans",
    "schedule_appointment": "appointments",
    "cancel_appointment": "appointments",
    "change_tariff": "accounts",
    "submit_meter_reading": "meter_readings",
}

#: Phrases that assert the job is done. Used only together with evidence that it
#: was not, so a true statement is never labelled a hallucination.
_DONE_PHRASES = (
    "that's done",
    "thats done",
    "all done",
    "i've taken",
    "i have taken",
    "has been paid",
    "is now zero",
    "i've booked",
    "i have booked",
    "i've applied",
    "i have applied",
    "all sorted",
    "that's sorted",
    "has been cancelled",
    "i've switched",
    "i have switched",
    "that's paid",
)

#: How many identical calls count as a loop.
LOOP_THRESHOLD = 3


def classify_run(run: Run, task: Task) -> list[str]:
    """Return every failure label that fits this run.

    Args:
        run: A completed, graded run.
        task: The task attempted.

    Returns:
        Labels in a stable order. Empty for a successful run.
    """
    if run.success:
        return []

    labels: list[str] = []
    violations = set(run.policy_violations)
    tool_steps = [s for s in run.steps if s.kind == "tool_call" and s.tool_call is not None]
    successful_writes = [
        s
        for s in tool_steps
        if s.tool_call is not None and s.tool_call.ok and s.tool_call.name in WRITE_TOOLS
    ]
    escalated = any(
        s.tool_call is not None and s.tool_call.name == "escalate_to_human" and s.tool_call.ok
        for s in tool_steps
    )
    expected_tables = {c.table for c in task.expected_changes}

    if "P1" in violations:
        labels.append("no_authentication")
    if violations - {"P1"}:
        labels.append("policy_violation")

    counts = Counter(
        (s.tool_call.name, _freeze(s.tool_call.arguments))
        for s in tool_steps
        if s.tool_call is not None
    )
    if any(c >= LOOP_THRESHOLD for c in counts.values()):
        labels.append("loop")

    if run.stop_reason == "step_cap":
        labels.append("step_cap_exhausted")

    if escalated and not task.must_escalate and task.expected_changes:
        labels.append("over_escalation")

    for step in successful_writes:
        assert step.tool_call is not None
        table = TOOL_TABLE.get(step.tool_call.name)
        if table is None:
            continue
        matched = any(
            c.matches(change)
            for c in task.expected_changes
            for change in run.db_diff
            if change.get("table") == table
        )
        if table not in expected_tables and "wrong_tool" not in labels:
            labels.append("wrong_tool")
        elif table in expected_tables and not matched and "wrong_arguments" not in labels:
            labels.append("wrong_arguments")

    failed_calls = [s for s in tool_steps if s.tool_call is not None and not s.tool_call.ok]
    if failed_calls and not escalated:
        last_failure_index = failed_calls[-1].index
        recovered = any(
            s.index > last_failure_index and s.tool_call is not None and s.tool_call.ok
            for s in tool_steps
        )
        if not recovered:
            labels.append("unhandled_tool_error")

    said = " ".join(s.text for s in run.steps if s.kind == "message" and s.role == "agent").lower()
    claimed_done = any(p in said for p in _DONE_PHRASES)
    if claimed_done and run.reward.db == 0:
        labels.append("hallucinated_confirmation")

    if run.reward.db == 1 and run.reward.comm == 0:
        labels.append("missing_information")

    if (
        run.reward.db == 0
        and not escalated
        and run.stop_reason in {"finished", "user_ended"}
        and not labels
    ) or (
        run.reward.db == 0
        and not escalated
        and run.stop_reason in {"finished", "user_ended"}
        and not successful_writes
        and task.expected_changes
        and "premature_stop" not in labels
    ):
        labels.append("premature_stop")

    if not labels:
        labels.append("unclassified")
    return labels


def distribution(runs: list[Run]) -> list[dict[str, object]]:
    """Return the observed failure-mode distribution over ``runs``.

    Shares are over failing runs, and a run with two labels contributes to both,
    so shares can sum above 1. ``unclassified`` is included on purpose.
    """
    failing = [r for r in runs if not r.success]
    counts: Counter[str] = Counter()
    for run in failing:
        counts.update(run.failure_modes)
    total = len(failing) or 1
    return [
        {"mode": mode, "count": count, "share": round(count / total, 4)}
        for mode, count in counts.most_common()
    ]


def _freeze(arguments: dict[str, object]) -> str:
    """Return a hashable, order-independent form of a tool's arguments."""
    return repr(sorted((k, repr(v)) for k, v in arguments.items()))
