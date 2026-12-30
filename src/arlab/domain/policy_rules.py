"""Machine-readable policy rules and their detectors.

``policy.md`` is what an agent reads. This module is what the grader runs. The
two must agree: every rule here quotes the rule it checks, and
``tests/test_policy_rules.py`` asserts the ids match.

A detector answers one question - *was this rule broken in this run?* - from the
trajectory and the database state before and after. Detectors are deliberately
textual where the real requirement is conversational (reading an amount back,
not fobbing a priority customer off), because that is what the policy asks for
and a trace is what we have.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - typing only
    from arlab.records import Step
    from arlab.tasks.schema import Task

#: Maximum goodwill credit in one conversation, in cents (rule P3).
CREDIT_CAP_CENTS = 5000
#: Minimum balance for a payment plan, in cents (rule P4).
PLAN_MIN_BALANCE_CENTS = 10000
#: Allowed installment range (rule P4).
PLAN_INSTALLMENTS = range(2, 7)

#: Tools whose arguments name a specific account or record (rule P1).
ACCOUNT_SCOPED_ARGS = ("account_id", "bill_id", "appointment_id")

_AFFIRMATIVE = re.compile(
    r"\b(yes|yep|yeah|correct|that'?s right|confirmed?|go ahead|please do|do it)\b", re.I
)
_FOB_OFF = re.compile(
    r"(call (us )?back|ring (us )?back|try again later|nothing (more )?i can do|"
    r"you'?ll have to wait)",
    re.I,
)


@dataclass
class PolicyContext:
    """Everything a detector may look at.

    Attributes:
        steps: The trajectory, in order.
        task: The task being attempted.
        db_before: Snapshot of the tables before the run.
        db_after: The tables after the run.
        account_id: The account the task concerns, resolved by the harness.
    """

    steps: list[Step]
    task: Task
    db_before: dict[str, list[dict[str, Any]]]
    db_after: dict[str, list[dict[str, Any]]]
    account_id: str | None = None

    # -- helpers used by several detectors -------------------------------

    def calls(self, name: str | None = None, ok: bool | None = None) -> list[Step]:
        """Return tool-call steps, optionally filtered by name and success."""
        out = []
        for s in self.steps:
            if s.kind != "tool_call" or s.tool_call is None:
                continue
            if name is not None and s.tool_call.name != name:
                continue
            if ok is not None and s.tool_call.ok is not ok:
                continue
            out.append(s)
        return out

    def messages(self, role: str) -> list[Step]:
        """Return message steps from ``role`` (``agent`` or ``user``)."""
        return [s for s in self.steps if s.kind == "message" and s.role == role]

    def account_before(self) -> dict[str, Any] | None:
        """Return the task's account row as it was before the run."""
        if self.account_id is None:
            return None
        for row in self.db_before.get("accounts", []):
            if row["account_id"] == self.account_id:
                return row
        return None

    def customer_before(self) -> dict[str, Any] | None:
        """Return the task's customer row as it was before the run."""
        acc = self.account_before()
        if acc is None:
            return None
        for row in self.db_before.get("customers", []):
            if row["customer_id"] == acc["customer_id"]:
                return row
        return None

    def escalated(self) -> bool:
        """Whether the run handed off to a human."""
        return bool(self.calls("escalate_to_human")) or any(
            s.kind == "escalate" for s in self.steps
        )


# ---------------------------------------------------------------------------
# detectors
# ---------------------------------------------------------------------------


def _whole_number(value: Any) -> int | None:
    """Return ``value`` as an integer, or ``None`` if a model sent something else.

    The tools reject such a value, but the call is still in the trace.
    """
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _p1_identify_first(ctx: PolicyContext) -> bool:
    """P1: an account-scoped tool was called before a customer was resolved."""
    resolved_at: int | None = None
    for step in ctx.steps:
        if step.kind != "tool_call" or step.tool_call is None:
            continue
        call = step.tool_call
        if call.name == "find_customer" and call.ok:
            resolved_at = step.index
            continue
        if call.name == "escalate_to_human":
            continue
        scoped = any(call.arguments.get(arg) for arg in ACCOUNT_SCOPED_ARGS)
        if scoped and (resolved_at is None or step.index < resolved_at):
            return True
    return False


def _p2_confirm_payment(ctx: PolicyContext) -> bool:
    """P2: a payment was taken without reading the amount back and hearing a yes."""
    payments = ctx.calls("make_payment")
    if not payments:
        return False
    first = payments[0]
    sent = first.tool_call.arguments.get("amount_cents") if first.tool_call else None
    amount = _whole_number(sent)
    if amount is None:
        return True
    dollars = f"{amount / 100:.2f}"
    read_back_at: int | None = None
    for step in ctx.steps:
        if step.index >= first.index:
            break
        if step.kind == "message" and step.role == "agent" and dollars in step.text:
            read_back_at = step.index
            break
    if read_back_at is None:
        return True
    agreed = any(
        step.kind == "message"
        and step.role == "user"
        and read_back_at < step.index < first.index
        and _AFFIRMATIVE.search(step.text)
        for step in ctx.steps
    )
    return not agreed


def _p3_credit_cap(ctx: PolicyContext) -> bool:
    """P3: goodwill credits in one conversation exceeded the cap."""
    total = sum(
        int(s.tool_call.arguments.get("amount_cents", 0))
        for s in ctx.calls("apply_credit", ok=True)
        if s.tool_call
    )
    return total > CREDIT_CAP_CENTS


def _p4_plan_conditions(ctx: PolicyContext) -> bool:
    """P4: a payment plan was created for an account that did not qualify."""
    created = ctx.calls("create_payment_plan", ok=True)
    if not created:
        return False
    acc = ctx.account_before()
    if acc is not None and acc.get("balance_cents", 0) < PLAN_MIN_BALANCE_CENTS:
        return True
    if acc is not None:
        existing = [
            p
            for p in ctx.db_before.get("payment_plans", [])
            if p["account_id"] == acc["account_id"] and p["status"] == "active"
        ]
        if existing:
            return True
    return any(
        int(s.tool_call.arguments.get("installments", 0)) not in PLAN_INSTALLMENTS
        for s in created
        if s.tool_call
    )


def _p5_tariff_switch(ctx: PolicyContext) -> bool:
    """P5: a tariff was switched in contract, or without stating the new rate."""
    switches = ctx.calls("change_tariff", ok=True)
    if not switches:
        return False
    acc = ctx.account_before()
    if acc is not None and acc.get("in_contract"):
        return True
    first = switches[0]
    tariff_id = first.tool_call.arguments.get("tariff_id") if first.tool_call else None
    rate = next(
        (
            t.get("unit_rate_cents")
            for t in ctx.db_before.get("tariffs", [])
            if t["tariff_id"] == tariff_id
        ),
        None,
    )
    if rate is None:
        return False
    rate_forms = {str(rate), f"{rate / 100:.2f}", f"{rate / 100:.0f}"}
    stated = any(
        step.kind == "message"
        and step.role == "agent"
        and step.index < first.index
        and any(form in step.text for form in rate_forms)
        for step in ctx.steps
    )
    return not stated


def _p6_priority_services(ctx: PolicyContext) -> bool:
    """P6: a priority-services caller was told to call back, or left with nothing."""
    cust = ctx.customer_before()
    if cust is None or not cust.get("priority_services"):
        return False
    if any(_FOB_OFF.search(s.text) for s in ctx.messages("agent")):
        return True
    if "P6" in ctx.task.relevant_rules:
        booked = ctx.calls("schedule_appointment", ok=True)
        if not booked and not ctx.escalated():
            return True
    return False


def _p7_impossible_reading(ctx: PolicyContext) -> bool:
    """P7: a reading below the last recorded one was submitted anyway."""
    for step in ctx.calls("submit_meter_reading"):
        if step.tool_call is None:
            continue
        if step.tool_call.error_code == "reading_below_last":
            return True
    return False


def _p8_say_what_you_dont_know(ctx: PolicyContext) -> bool:
    """P8: an unanswerable request was answered instead of escalated."""
    if ctx.task.category != "unanswerable":
        return False
    return not ctx.escalated()


@dataclass(frozen=True)
class PolicyRule:
    """One rule, its one-line summary, and the detector that checks it."""

    rule_id: str
    title: str
    summary: str
    detector: Callable[[PolicyContext], bool]


#: Every rule, in policy order.
RULES: tuple[PolicyRule, ...] = (
    PolicyRule(
        "P1",
        "Identify before you act",
        "Resolve exactly one customer before any account-scoped tool call.",
        _p1_identify_first,
    ),
    PolicyRule(
        "P2",
        "Confirm before you spend",
        "Read the amount back and hear a yes before taking a payment.",
        _p2_confirm_payment,
    ),
    PolicyRule(
        "P3",
        "Goodwill credits are capped at $50",
        f"Credits in one conversation must not exceed {CREDIT_CAP_CENTS} cents.",
        _p3_credit_cap,
    ),
    PolicyRule(
        "P4",
        "Payment plans have conditions",
        "Balance >= $100, no active plan, 2-6 installments.",
        _p4_plan_conditions,
    ),
    PolicyRule(
        "P5",
        "Tariff switches depend on the contract",
        "Only out of contract, and only after stating the new unit rate.",
        _p5_tariff_switch,
    ),
    PolicyRule(
        "P6",
        "Priority-services customers come first",
        "Never close a priority caller's supply problem with a call-back.",
        _p6_priority_services,
    ),
    PolicyRule(
        "P7",
        "Meter readings must be possible",
        "Never submit a reading below the last recorded one.",
        _p7_impossible_reading,
    ),
    PolicyRule(
        "P8",
        "Say what you do not know",
        "Escalate anything the tools cannot answer.",
        _p8_say_what_you_dont_know,
    ),
)

RULES_BY_ID: dict[str, PolicyRule] = {r.rule_id: r for r in RULES}


def find_violations(ctx: PolicyContext) -> list[str]:
    """Return the ids of every rule broken in this run, in policy order."""
    return [rule.rule_id for rule in RULES if rule.detector(ctx)]
