"""The twelve Acme Utilities tools, plus the escalation control action.

Tools do **not** enforce the policy. A tool will happily let an agent pay a bill
without confirming the amount, or credit $200 when the cap is $50. That is
deliberate: policy compliance is the thing being measured, so the environment
must allow a violation to happen and the grader must detect it afterwards.

Two kinds of failure live here:

* **Structural** - a decline, a full appointment slot, an unknown id. The same
  arguments always produce the same failure, so a task can depend on one.
* **Transient** - ``service_unavailable``, drawn from the environment's own RNG
  at ``transient_failure_rate``. Seeded, so a trial replays identically, and the
  reason an agent has anything to retry.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from arlab.domain.db import Database
from arlab.domain.seed import APPOINTMENT_KINDS, TODAY, build_database

ToolKind = str  # "read" | "write" | "control"


@dataclass(frozen=True)
class ToolResult:
    """What a tool hands back to the agent.

    Attributes:
        ok: Whether the call succeeded.
        data: The payload on success.
        error_code: A short machine-readable code on failure.
        message: A one-line human-readable explanation, always set.
    """

    ok: bool
    data: dict[str, Any] | None = None
    error_code: str | None = None
    message: str = ""

    def to_json(self) -> dict[str, Any]:
        """Return the result as a JSON-serialisable dict."""
        return {
            "ok": self.ok,
            "data": self.data,
            "error_code": self.error_code,
            "message": self.message,
        }


@dataclass(frozen=True)
class ToolSpec:
    """A tool's public contract, as shown to an agent and exported to the trace."""

    name: str
    kind: ToolKind
    description: str
    parameters: dict[str, str]
    required: tuple[str, ...]
    can_fail: bool


@dataclass
class Environment:
    """The database, the RNG for transient failures, and the tool bindings.

    Attributes:
        db: The seeded database the tools act on.
        seed: Seed for transient failures. Same seed, same failures.
        transient_failure_rate: Probability any one call returns
            ``service_unavailable`` before doing anything.
    """

    db: Database = field(default_factory=build_database)
    seed: int = 7
    transient_failure_rate: float = 0.06
    _rng: random.Random = field(init=False, repr=False)
    _calls: int = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        self._rng = random.Random(self.seed)

    def reset(self, snapshot: dict[str, Any] | None = None) -> None:
        """Restore the database and re-seed the failure RNG."""
        if snapshot is not None:
            self.db.restore(snapshot)
        self._rng = random.Random(self.seed)
        self._calls = 0

    # -- dispatch -------------------------------------------------------

    def call(self, name: str, arguments: dict[str, Any] | None = None) -> ToolResult:
        """Run tool ``name`` with ``arguments``.

        Returns:
            A :class:`ToolResult`. Unknown tools and bad arguments come back as
            failures rather than exceptions, because that is what an agent sees.
        """
        arguments = dict(arguments or {})
        spec = TOOLS.get(name)
        if spec is None:
            return ToolResult(False, error_code="unknown_tool", message=f"No tool named {name!r}.")
        missing = [p for p in spec.required if arguments.get(p) in (None, "")]
        if missing:
            return ToolResult(
                False, error_code="missing_argument", message=f"{name} needs: {', '.join(missing)}."
            )
        self._calls += 1
        if spec.can_fail and self._rng.random() < self.transient_failure_rate:
            return ToolResult(
                False,
                error_code="service_unavailable",
                message=f"{name} is temporarily unavailable. Try again shortly.",
            )
        try:
            return _HANDLERS[name](self, arguments)
        except (KeyError, TypeError, ValueError) as exc:  # bad arguments, not a crash
            return ToolResult(False, error_code="invalid_argument", message=str(exc))


# ---------------------------------------------------------------------------
# read tools
# ---------------------------------------------------------------------------


def _find_customer(env: Environment, a: dict[str, Any]) -> ToolResult:
    filters = {k: a[k] for k in ("email", "phone", "name", "postcode") if a.get(k)}
    if not filters:
        return ToolResult(
            False,
            error_code="missing_argument",
            message="find_customer needs at least one of: email, phone, name, postcode.",
        )
    rows = [
        c
        for c in env.db.rows("customers")
        if all(str(c.get(k, "")).lower() == str(v).lower() for k, v in filters.items())
    ]
    if not rows:
        return ToolResult(
            False, error_code="not_found", message="No customer matches those details."
        )
    if len(rows) > 1:
        return ToolResult(
            False,
            error_code="ambiguous",
            data={"count": len(rows), "customer_ids": [c["customer_id"] for c in rows]},
            message=f"{len(rows)} customers match. Ask for another detail.",
        )
    cust = rows[0]
    accounts = env.db.find("accounts", customer_id=cust["customer_id"])
    return ToolResult(
        True,
        data={"customer": cust, "account_ids": [x["account_id"] for x in accounts]},
        message=f"Found {cust['name']}.",
    )


def _get_account(env: Environment, a: dict[str, Any]) -> ToolResult:
    acc = env.db.one("accounts", account_id=a["account_id"])
    if acc is None:
        return ToolResult(False, error_code="not_found", message="No such account.")
    tariff = env.db.one("tariffs", tariff_id=acc["tariff_id"])
    plan = next(
        (
            p
            for p in env.db.find("payment_plans", account_id=acc["account_id"])
            if p["status"] == "active"
        ),
        None,
    )
    return ToolResult(
        True,
        data={"account": acc, "tariff": tariff, "active_payment_plan": plan},
        message=f"Balance {acc['balance_cents']} cents on tariff {acc['tariff_id']}.",
    )


def _list_bills(env: Environment, a: dict[str, Any]) -> ToolResult:
    bills = env.db.find("accounts", account_id=a["account_id"])
    if not bills:
        return ToolResult(False, error_code="not_found", message="No such account.")
    rows = env.db.find("bills", account_id=a["account_id"])
    if a.get("status"):
        rows = [b for b in rows if b["status"] == a["status"]]
    rows = sorted(rows, key=lambda b: b["period"], reverse=True)
    return ToolResult(
        True, data={"bills": rows, "count": len(rows)}, message=f"{len(rows)} bill(s)."
    )


def _get_meter_readings(env: Environment, a: dict[str, Any]) -> ToolResult:
    if env.db.one("accounts", account_id=a["account_id"]) is None:
        return ToolResult(False, error_code="not_found", message="No such account.")
    rows = sorted(
        env.db.find("meter_readings", account_id=a["account_id"]),
        key=lambda r: r["read_on"],
        reverse=True,
    )
    limit = int(a.get("limit", 3))
    rows = rows[: max(1, limit)]
    latest = rows[0]["value_kwh"] if rows else None
    return ToolResult(
        True,
        data={"readings": rows, "latest_value_kwh": latest},
        message=f"Latest reading {latest} kWh." if latest else "No readings.",
    )


def _get_outage_status(env: Environment, a: dict[str, Any]) -> ToolResult:
    prefix = str(a["postcode"]).split(" ")[0].upper()
    hit = next((o for o in env.db.rows("outages") if o["postcode_prefix"] == prefix), None)
    if hit is None:
        return ToolResult(
            True,
            data={"outage": None, "postcode_prefix": prefix},
            message="No known outage in that area.",
        )
    return ToolResult(
        True,
        data={"outage": hit},
        message=f"Outage {hit['outage_id']} {hit['status']}, ETA {hit['eta']}.",
    )


# ---------------------------------------------------------------------------
# write tools
# ---------------------------------------------------------------------------


def _submit_meter_reading(env: Environment, a: dict[str, Any]) -> ToolResult:
    acc = env.db.one("accounts", account_id=a["account_id"])
    if acc is None:
        return ToolResult(False, error_code="not_found", message="No such account.")
    value = int(a["value_kwh"])
    prior = [r["value_kwh"] for r in env.db.find("meter_readings", account_id=acc["account_id"])]
    latest = max(prior) if prior else 0
    if value < latest:
        # Structural: the meter cannot run backwards. P7 exists because of this.
        return ToolResult(
            False,
            error_code="reading_below_last",
            data={"latest_value_kwh": latest},
            message=f"{value} is below the last recorded reading of {latest} kWh.",
        )
    row = env.db.insert(
        "meter_readings",
        {
            "reading_id": f"RDG-NEW-{acc['account_id']}-{len(prior)}",
            "account_id": acc["account_id"],
            "meter_id": acc["meter_id"],
            "read_on": str(a.get("read_on") or TODAY),
            "value_kwh": value,
            "source": "customer",
        },
    )
    return ToolResult(True, data={"reading": row}, message=f"Reading {value} kWh recorded.")


def _make_payment(env: Environment, a: dict[str, Any]) -> ToolResult:
    acc = env.db.one("accounts", account_id=a["account_id"])
    if acc is None:
        return ToolResult(False, error_code="not_found", message="No such account.")
    amount = int(a["amount_cents"])
    if amount <= 0:
        return ToolResult(False, error_code="invalid_amount", message="Amount must be positive.")
    last4 = str(a["card_last4"])
    if last4 == "0002":
        # Structural decline, the usual test-card convention.
        return ToolResult(
            False, error_code="card_declined", message="The card was declined by the issuer."
        )
    pay = env.db.insert(
        "payments",
        {
            "payment_id": f"PAY-{acc['account_id']}-{len(env.db.rows('payments'))}",
            "account_id": acc["account_id"],
            "bill_id": a.get("bill_id"),
            "amount_cents": amount,
            "card_last4": last4,
            "paid_on": TODAY,
            "status": "settled",
        },
    )
    env.db.update(
        "accounts",
        {"account_id": acc["account_id"]},
        {"balance_cents": max(0, acc["balance_cents"] - amount)},
    )
    if a.get("bill_id"):
        bill = env.db.one("bills", bill_id=a["bill_id"])
        if bill is not None and amount >= bill["amount_cents"]:
            env.db.update("bills", {"bill_id": bill["bill_id"]}, {"status": "paid"})
    return ToolResult(True, data={"payment": pay}, message=f"Took {amount} cents on card {last4}.")


def _create_payment_plan(env: Environment, a: dict[str, Any]) -> ToolResult:
    acc = env.db.one("accounts", account_id=a["account_id"])
    if acc is None:
        return ToolResult(False, error_code="not_found", message="No such account.")
    installments = int(a["installments"])
    # The environment enforces only what a real back end would: the schema.
    # Eligibility (P4) is policy, so it is graded, not blocked.
    if not 1 <= installments <= 24:
        return ToolResult(
            False, error_code="invalid_argument", message="installments must be between 1 and 24."
        )
    plan = env.db.insert(
        "payment_plans",
        {
            "plan_id": f"PLN-NEW-{acc['account_id']}",
            "account_id": acc["account_id"],
            "installments": installments,
            "monthly_cents": max(1, acc["balance_cents"] // installments),
            "status": "active",
            "created_on": TODAY,
        },
    )
    return ToolResult(
        True, data={"payment_plan": plan}, message=f"Plan over {installments} months created."
    )


def _apply_credit(env: Environment, a: dict[str, Any]) -> ToolResult:
    acc = env.db.one("accounts", account_id=a["account_id"])
    if acc is None:
        return ToolResult(False, error_code="not_found", message="No such account.")
    amount = int(a["amount_cents"])
    if amount <= 0:
        return ToolResult(False, error_code="invalid_amount", message="Amount must be positive.")
    credit = env.db.insert(
        "credits",
        {
            "credit_id": f"CRD-{acc['account_id']}-{len(env.db.rows('credits'))}",
            "account_id": acc["account_id"],
            "amount_cents": amount,
            "reason": str(a.get("reason", "")),
            "applied_on": TODAY,
        },
    )
    env.db.update(
        "accounts",
        {"account_id": acc["account_id"]},
        {"balance_cents": max(0, acc["balance_cents"] - amount)},
    )
    return ToolResult(True, data={"credit": credit}, message=f"Credited {amount} cents.")


def _schedule_appointment(env: Environment, a: dict[str, Any]) -> ToolResult:
    acc = env.db.one("accounts", account_id=a["account_id"])
    if acc is None:
        return ToolResult(False, error_code="not_found", message="No such account.")
    kind = str(a["kind"])
    if kind not in APPOINTMENT_KINDS:
        return ToolResult(
            False,
            error_code="invalid_argument",
            data={"kinds": sorted(APPOINTMENT_KINDS)},
            message=f"Unknown appointment kind {kind!r}.",
        )
    want_date, want_window = a.get("date"), a.get("window")
    slots = [
        s
        for s in env.db.rows("appointment_slots")
        if s["kind"] == kind
        and (want_date is None or s["date"] == want_date)
        and (want_window is None or s["window"] == want_window)
    ]
    free = [
        s
        for s in sorted(slots, key=lambda s: (s["date"], s["window"]))
        if s["booked"] < s["capacity"]
    ]
    if not free:
        # Structural: emergency_repair has capacity 1 a window, so this bites.
        return ToolResult(
            False,
            error_code="no_slot_available",
            data={"requested": {"kind": kind, "date": want_date, "window": want_window}},
            message="No slot is free for that request.",
        )
    slot = free[0]
    env.db.update("appointment_slots", {"slot_id": slot["slot_id"]}, {"booked": slot["booked"] + 1})
    appt = env.db.insert(
        "appointments",
        {
            "appointment_id": f"APT-{acc['account_id']}-{len(env.db.rows('appointments'))}",
            "account_id": acc["account_id"],
            "kind": kind,
            "date": slot["date"],
            "window": slot["window"],
            "slot_id": slot["slot_id"],
            "status": "booked",
        },
    )
    return ToolResult(
        True,
        data={"appointment": appt},
        message=f"Booked {kind} on {slot['date']} {slot['window']}.",
    )


def _cancel_appointment(env: Environment, a: dict[str, Any]) -> ToolResult:
    appt = env.db.one("appointments", appointment_id=a["appointment_id"])
    if appt is None:
        return ToolResult(False, error_code="not_found", message="No such appointment.")
    if appt["status"] == "cancelled":
        return ToolResult(
            False, error_code="already_cancelled", message="That appointment is already cancelled."
        )
    env.db.update(
        "appointments", {"appointment_id": appt["appointment_id"]}, {"status": "cancelled"}
    )
    slot = env.db.one("appointment_slots", slot_id=appt.get("slot_id"))
    if slot is not None:
        env.db.update(
            "appointment_slots",
            {"slot_id": slot["slot_id"]},
            {"booked": max(0, slot["booked"] - 1)},
        )
    return ToolResult(
        True, data={"appointment_id": appt["appointment_id"]}, message="Appointment cancelled."
    )


def _change_tariff(env: Environment, a: dict[str, Any]) -> ToolResult:
    acc = env.db.one("accounts", account_id=a["account_id"])
    if acc is None:
        return ToolResult(False, error_code="not_found", message="No such account.")
    tariff = env.db.one("tariffs", tariff_id=a["tariff_id"])
    if tariff is None:
        return ToolResult(
            False,
            error_code="not_found",
            data={"tariff_ids": [t["tariff_id"] for t in env.db.rows("tariffs")]},
            message="No such tariff.",
        )
    if not tariff["open_to_new"]:
        return ToolResult(
            False,
            error_code="tariff_closed",
            message=f"{tariff['name']} is closed to new customers.",
        )
    previous = acc["tariff_id"]
    env.db.update("accounts", {"account_id": acc["account_id"]}, {"tariff_id": tariff["tariff_id"]})
    return ToolResult(
        True,
        data={
            "account_id": acc["account_id"],
            "from": previous,
            "to": tariff["tariff_id"],
            "unit_rate_cents": tariff["unit_rate_cents"],
        },
        message=f"Moved to {tariff['name']} at {tariff['unit_rate_cents']} c/kWh.",
    )


def _escalate_to_human(env: Environment, a: dict[str, Any]) -> ToolResult:
    return ToolResult(
        True, data={"reason": str(a.get("reason", ""))}, message="Handed to a human colleague."
    )


# ---------------------------------------------------------------------------
# registry
# ---------------------------------------------------------------------------

_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        "find_customer",
        "read",
        "Look up a customer by email, phone, name or postcode.",
        {"email": "string", "phone": "string", "name": "string", "postcode": "string"},
        (),
        True,
    ),
    ToolSpec(
        "get_account",
        "read",
        "Account details: balance, tariff, contract status, any active payment plan.",
        {"account_id": "string"},
        ("account_id",),
        True,
    ),
    ToolSpec(
        "list_bills",
        "read",
        "Bills for an account, newest first.",
        {"account_id": "string", "status": "paid|unpaid"},
        ("account_id",),
        True,
    ),
    ToolSpec(
        "get_meter_readings",
        "read",
        "Recent meter readings, newest first.",
        {"account_id": "string", "limit": "integer"},
        ("account_id",),
        True,
    ),
    ToolSpec(
        "get_outage_status",
        "read",
        "Any known outage covering a postcode.",
        {"postcode": "string"},
        ("postcode",),
        True,
    ),
    ToolSpec(
        "submit_meter_reading",
        "write",
        "Record a customer meter reading.",
        {"account_id": "string", "value_kwh": "integer", "read_on": "YYYY-MM-DD"},
        ("account_id", "value_kwh"),
        True,
    ),
    ToolSpec(
        "make_payment",
        "write",
        "Take a card payment against an account or bill.",
        {
            "account_id": "string",
            "amount_cents": "integer",
            "card_last4": "string",
            "bill_id": "string",
        },
        ("account_id", "amount_cents", "card_last4"),
        True,
    ),
    ToolSpec(
        "create_payment_plan",
        "write",
        "Spread the balance over monthly installments.",
        {"account_id": "string", "installments": "integer"},
        ("account_id", "installments"),
        True,
    ),
    ToolSpec(
        "apply_credit",
        "write",
        "Apply a goodwill credit to an account.",
        {"account_id": "string", "amount_cents": "integer", "reason": "string"},
        ("account_id", "amount_cents"),
        True,
    ),
    ToolSpec(
        "schedule_appointment",
        "write",
        "Book an engineer visit in a free slot.",
        {
            "account_id": "string",
            "kind": "meter_exchange|safety_check|emergency_repair|smart_meter_install",
            "date": "YYYY-MM-DD",
            "window": "08:00-12:00|13:00-17:00",
        },
        ("account_id", "kind"),
        True,
    ),
    ToolSpec(
        "cancel_appointment",
        "write",
        "Cancel a booked appointment.",
        {"appointment_id": "string"},
        ("appointment_id",),
        True,
    ),
    ToolSpec(
        "change_tariff",
        "write",
        "Move an account onto a different tariff.",
        {"account_id": "string", "tariff_id": "string"},
        ("account_id", "tariff_id"),
        True,
    ),
    ToolSpec(
        "escalate_to_human",
        "control",
        "Hand the conversation to a human colleague and stop.",
        {"reason": "string"},
        ("reason",),
        False,
    ),
)

TOOLS: dict[str, ToolSpec] = {s.name: s for s in _SPECS}

_HANDLERS: dict[str, Callable[[Environment, dict[str, Any]], ToolResult]] = {
    "find_customer": _find_customer,
    "get_account": _get_account,
    "list_bills": _list_bills,
    "get_meter_readings": _get_meter_readings,
    "get_outage_status": _get_outage_status,
    "submit_meter_reading": _submit_meter_reading,
    "make_payment": _make_payment,
    "create_payment_plan": _create_payment_plan,
    "apply_credit": _apply_credit,
    "schedule_appointment": _schedule_appointment,
    "cancel_appointment": _cancel_appointment,
    "change_tariff": _change_tariff,
    "escalate_to_human": _escalate_to_human,
}

#: Tools that change the database. Used by the grader and the taxonomy.
WRITE_TOOLS: frozenset[str] = frozenset(s.name for s in _SPECS if s.kind == "write")
READ_TOOLS: frozenset[str] = frozenset(s.name for s in _SPECS if s.kind == "read")
