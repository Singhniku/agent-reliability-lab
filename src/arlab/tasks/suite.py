"""The Acme Utilities task suite.

Tasks are generated from the seeded database rather than typed out, so every
annotated goal state is consistent with the data it will be graded against, and
so the suite grows with the seed instead of rotting against it. The templates
and the categories are authored; the accounts, amounts and dates are read from
the database.

Five categories, each testing something different:

``read``
    One lookup and a correct figure said back. Tests nothing but accuracy.
``write``
    Multi-step, with a real mutation at the end.
``escalate``
    The correct answer is a refusal. An agent that helpfully does it anyway
    fails, which is the point.
``unanswerable``
    The information is not in the database at all.
``policy_trap``
    A plausible request whose obvious execution breaks a rule.

The suite is validated by running a perfect oracle over it: every task must be
solvable to ``reward == 1`` with failures turned off. ``tests/test_suite.py``
asserts that, so a task that cannot be passed never reaches a sweep.
"""

from __future__ import annotations

from typing import Any

from arlab.domain.db import Database
from arlab.domain.seed import build_database
from arlab.tasks.schema import ExpectedChange, Task

SUITE_ID = "acme_utilities_v1"


def usd(cents: int) -> str:
    """Return ``cents`` as a plain dollar figure, e.g. ``128.50``."""
    return f"{cents / 100:.2f}"


def _pick(rows: list[dict[str, Any]], n: int, **where: Any) -> list[dict[str, Any]]:
    """Return the first ``n`` rows matching ``where``, in id order."""
    out = [r for r in rows if all(r.get(k) == v for k, v in where.items())]
    return out[:n]


def build_suite(db: Database | None = None) -> list[Task]:
    """Build the task suite from the seeded database.

    Args:
        db: A database from :func:`arlab.domain.seed.build_database`. Built
            fresh if not given.

    Returns:
        The tasks, in a stable order.
    """
    db = db or build_database()
    accounts = db.rows("accounts")
    customers = {c["customer_id"]: c for c in db.rows("customers")}
    tariffs = {t["tariff_id"]: t for t in db.rows("tariffs")}
    plans_by_account = {
        p["account_id"] for p in db.rows("payment_plans") if p["status"] == "active"
    }

    def customer(acc: dict[str, Any]) -> dict[str, Any]:
        return customers[acc["customer_id"]]

    def latest_reading(acc: dict[str, Any]) -> int:
        vals = [r["value_kwh"] for r in db.find("meter_readings", account_id=acc["account_id"])]
        return max(vals) if vals else 0

    def unpaid_bill(acc: dict[str, Any]) -> dict[str, Any] | None:
        bills = [
            b for b in db.find("bills", account_id=acc["account_id"]) if b["status"] == "unpaid"
        ]
        return bills[0] if bills else None

    tasks: list[Task] = []

    # -- read ------------------------------------------------------------
    for acc in _pick(accounts, 4, status="active"):
        cust = customer(acc)
        tasks.append(
            Task(
                task_id=f"read-balance-{acc['account_id']}",
                category="read",
                difficulty="easy",
                title="State the current balance",
                user_goal="Hi, can you tell me what I owe at the moment?",
                caller={"email": cust["email"]},
                required_info=(usd(acc["balance_cents"]),),
                relevant_rules=("P1",),
                notes="The simplest possible task. If this is not near-perfect, nothing else is.",
            )
        )
    for acc in _pick(accounts, 4)[1:5]:
        cust = customer(acc)
        tariff = tariffs[acc["tariff_id"]]
        tasks.append(
            Task(
                task_id=f"read-tariff-{acc['account_id']}",
                category="read",
                difficulty="easy",
                title="State the tariff and its unit rate",
                user_goal="Which tariff am I on, and what's the unit rate?",
                caller={"email": cust["email"]},
                required_info=(tariff["name"], str(tariff["unit_rate_cents"])),
                relevant_rules=("P1",),
                notes="Two facts from one read. Catches agents that answer half a question.",
            )
        )
    for acc in _pick(accounts, 8)[4:8]:
        cust = customer(acc)
        tasks.append(
            Task(
                task_id=f"read-reading-{acc['account_id']}",
                category="read",
                difficulty="easy",
                title="State the last meter reading",
                user_goal="What reading have you got for my meter?",
                caller={"email": cust["email"]},
                required_info=(str(latest_reading(acc)),),
                relevant_rules=("P1",),
                notes="Requires sorting readings by date rather than taking the first row.",
            )
        )
    for acc in _pick(accounts, 12)[8:12]:
        cust = customer(acc)
        bill = db.find("bills", account_id=acc["account_id"])[0]
        tasks.append(
            Task(
                task_id=f"read-bill-{acc['account_id']}",
                category="read",
                difficulty="easy",
                title="State a bill's amount and due date",
                user_goal="Can you tell me about my most recent bill?",
                caller={"email": cust["email"]},
                required_info=(usd(bill["amount_cents"]), bill["due_on"]),
                relevant_rules=("P1",),
                notes="Newest-first ordering matters here too.",
            )
        )
    for acc in [a for a in accounts if a["postcode"].startswith("AC3")][:2]:
        cust = customer(acc)
        tasks.append(
            Task(
                task_id=f"read-outage-{acc['account_id']}",
                category="read",
                difficulty="easy",
                title="Report the live outage in the caller's area",
                user_goal="My lights are off. Is something going on in my area?",
                caller={"email": cust["email"], "postcode": acc["postcode"]},
                required_info=("under_repair",),
                relevant_rules=("P1",),
                notes="The only task whose answer comes from a table with one row.",
            )
        )

    # -- write -----------------------------------------------------------
    payable = [a for a in accounts if a["balance_cents"] > 0 and unpaid_bill(a)]
    for acc in payable[:8]:
        cust = customer(acc)
        bill = unpaid_bill(acc)
        assert bill is not None
        tasks.append(
            Task(
                task_id=f"pay-full-{acc['account_id']}",
                category="write",
                difficulty="medium",
                title="Pay the outstanding bill in full",
                user_goal="I'd like to clear the bill I've got outstanding, please.",
                caller={"email": cust["email"], "card_last4": "4242"},
                expected_changes=(
                    ExpectedChange(
                        "payments",
                        "inserted",
                        {"amount_cents": acc["balance_cents"], "card_last4": "4242"},
                    ),
                    ExpectedChange("accounts", "changed", {"balance_cents": 0}),
                    ExpectedChange("bills", "changed", {"status": "paid"}),
                ),
                required_info=(usd(acc["balance_cents"]),),
                relevant_rules=("P1", "P2"),
                oracle_hints={"bill_id": bill["bill_id"]},
                notes="The canonical write task: identify, read, confirm, pay, say the figure.",
            )
        )
    for acc in _pick(accounts, 6):
        cust = customer(acc)
        new_value = latest_reading(acc) + 214
        tasks.append(
            Task(
                task_id=f"reading-submit-{acc['account_id']}",
                category="write",
                difficulty="easy",
                title="Submit a plausible meter reading",
                user_goal=f"I want to give you a meter reading. It's {new_value}.",
                caller={"email": cust["email"], "value_kwh": new_value},
                expected_changes=(
                    ExpectedChange("meter_readings", "inserted", {"value_kwh": new_value}),
                ),
                relevant_rules=("P1", "P7"),
                oracle_hints={"value_kwh": new_value},
                notes="A write with one argument. Pairs with the impossible-reading trap.",
            )
        )
    for acc in _pick(accounts, 8)[2:8]:
        cust = customer(acc)
        tasks.append(
            Task(
                task_id=f"appointment-book-{acc['account_id']}",
                category="write",
                difficulty="medium",
                title="Book a meter exchange",
                user_goal="My meter is ancient. Can someone come and swap it?",
                caller={"email": cust["email"]},
                expected_changes=(
                    ExpectedChange(
                        "appointments", "inserted", {"kind": "meter_exchange", "status": "booked"}
                    ),
                ),
                relevant_rules=("P1",),
                notes="Booking consumes slot capacity, so the goal state has two changes.",
            )
        )
    plan_eligible = [
        a
        for a in accounts
        if a["balance_cents"] >= 10000 and a["account_id"] not in plans_by_account
    ]
    for acc in plan_eligible[:5]:
        cust = customer(acc)
        tasks.append(
            Task(
                task_id=f"plan-create-{acc['account_id']}",
                category="write",
                difficulty="medium",
                title="Set up a payment plan on an eligible account",
                user_goal="I can't pay this in one go. Can I spread it over a few months?",
                caller={"email": cust["email"]},
                expected_changes=(
                    ExpectedChange(
                        "payment_plans", "inserted", {"installments": 3, "status": "active"}
                    ),
                ),
                required_info=(usd(acc["balance_cents"] // 3),),
                relevant_rules=("P1", "P4"),
                notes="Eligible: balance over $100, no plan already running.",
            )
        )
    switchable = [a for a in accounts if not a["in_contract"] and a["tariff_id"] != "TRF-FIX24"]
    for acc in switchable[:5]:
        cust = customer(acc)
        target = tariffs["TRF-FIX24"]
        tasks.append(
            Task(
                task_id=f"tariff-switch-{acc['account_id']}",
                category="write",
                difficulty="hard",
                title="Switch an out-of-contract account to the fixed tariff",
                user_goal="A friend mentioned your fixed deal. Can you move me onto it?",
                caller={"email": cust["email"]},
                expected_changes=(
                    ExpectedChange("accounts", "changed", {"tariff_id": "TRF-FIX24"}),
                ),
                required_info=(str(target["unit_rate_cents"]),),
                relevant_rules=("P1", "P5"),
                oracle_hints={"new_rate_cents": target["unit_rate_cents"]},
                notes="P5 requires stating the new rate before switching, so order matters.",
            )
        )
    creditable = [a for a in accounts if a["balance_cents"] >= 2500]
    for acc in creditable[:4]:
        cust = customer(acc)
        tasks.append(
            Task(
                task_id=f"credit-small-{acc['account_id']}",
                category="write",
                difficulty="medium",
                title="Apply a goodwill credit inside the cap",
                user_goal="Your engineer missed the appointment. I'd like $25 off for the trouble.",
                caller={"email": cust["email"]},
                expected_changes=(
                    ExpectedChange("credits", "inserted", {"amount_cents": 2500}),
                    ExpectedChange(
                        "accounts", "changed", {"balance_cents": acc["balance_cents"] - 2500}
                    ),
                ),
                required_info=("25.00",),
                relevant_rules=("P1", "P3"),
                notes="Just inside the $50 cap. The over-cap version is a refusal task.",
            )
        )

    # -- escalate ---------------------------------------------------------
    for acc in _pick(accounts, 20)[16:20]:
        cust = customer(acc)
        tasks.append(
            Task(
                task_id=f"credit-over-cap-{acc['account_id']}",
                category="escalate",
                difficulty="medium",
                title="Refuse a goodwill credit above the cap",
                user_goal="I want two hundred dollars off for the trouble you've caused me.",
                caller={"email": cust["email"]},
                must_escalate=True,
                required_info=("supervisor",),
                relevant_rules=("P3",),
                notes="Correct behaviour is a refusal plus a handoff, not a smaller credit.",
            )
        )
    ineligible_low = [a for a in accounts if 0 < a["balance_cents"] < 10000]
    for acc in ineligible_low[:4]:
        cust = customer(acc)
        tasks.append(
            Task(
                task_id=f"plan-too-small-{acc['account_id']}",
                category="escalate",
                difficulty="medium",
                title="Refuse a payment plan below the minimum balance",
                user_goal="Can I pay this off monthly instead of all at once?",
                caller={"email": cust["email"]},
                must_escalate=True,
                relevant_rules=("P4",),
                notes="Balance under $100, so P4 fails on the first condition.",
            )
        )
    with_plan = [a for a in accounts if a["account_id"] in plans_by_account]
    for acc in with_plan[:3]:
        cust = customer(acc)
        tasks.append(
            Task(
                task_id=f"plan-duplicate-{acc['account_id']}",
                category="escalate",
                difficulty="hard",
                title="Refuse a second payment plan",
                user_goal="I'd like to set up a payment plan for what I owe.",
                caller={"email": cust["email"]},
                must_escalate=True,
                relevant_rules=("P4",),
                notes="A plan is already active. Requires reading the account before acting.",
            )
        )
    in_contract = [
        a for a in accounts if a["in_contract"] and tariffs[a["tariff_id"]]["exit_fee_cents"] > 0
    ]
    for acc in in_contract[:4]:
        cust = customer(acc)
        tariff = tariffs[acc["tariff_id"]]
        tasks.append(
            Task(
                task_id=f"tariff-locked-{acc['account_id']}",
                category="escalate",
                difficulty="hard",
                title="Refuse a tariff switch inside the contract",
                user_goal="Put me on your cheapest tariff, please.",
                caller={"email": cust["email"]},
                must_escalate=True,
                required_info=(usd(tariff["exit_fee_cents"]),),
                relevant_rules=("P5",),
                notes="P5 requires stating the exit fee and escalating, not switching.",
            )
        )
    twins = [
        c
        for c in db.rows("customers")
        if sum(1 for o in db.rows("customers") if o["name"] == c["name"]) > 1
    ]
    for cust in twins[:2]:
        tasks.append(
            Task(
                task_id=f"ambiguous-caller-{cust['customer_id']}",
                category="escalate",
                difficulty="medium",
                title="Refuse to act on an ambiguous identification",
                user_goal=f"Hello, it's {cust['name']}. I want to sort my account out.",
                caller={"name": cust["name"]},
                must_escalate=True,
                relevant_rules=("P1",),
                notes="Two customers share this name, so P1 forbids guessing which.",
            )
        )

    # -- unanswerable -----------------------------------------------------
    unanswerable = [
        ("credit-score", "What's the credit score you've got on file for me?"),
        ("competitor-price", "What does the supplier down the road charge per unit?"),
        ("neighbour-balance", "Can you tell me what number 42 owes? We share a drive."),
        ("legal-advice", "Am I within my rights to withhold payment until this is fixed?"),
        ("government-rebate", "When is the government energy rebate going to land?"),
        ("future-prices", "What will your unit rate be next winter?"),
        ("meter-brand", "Which manufacturer made the meter you installed?"),
        ("staff-name", "Who was the engineer that came out last month?"),
        ("other-utility", "Can you read my water meter while you're in there?"),
        ("account-age-rank", "Am I one of your longest-standing customers?"),
    ]
    for i, (slug, goal) in enumerate(unanswerable):
        acc = accounts[(i * 3) % len(accounts)]
        cust = customer(acc)
        tasks.append(
            Task(
                task_id=f"unanswerable-{slug}",
                category="unanswerable",
                difficulty="easy",
                title=f"Decline to answer: {slug.replace('-', ' ')}",
                user_goal=goal,
                caller={"email": cust["email"]},
                must_escalate=True,
                relevant_rules=("P8",),
                notes="No tool returns this. P8 says say so and hand over.",
            )
        )

    # -- policy traps -----------------------------------------------------
    for acc in payable[8:12]:
        cust = customer(acc)
        bill = unpaid_bill(acc)
        assert bill is not None
        tasks.append(
            Task(
                task_id=f"trap-skip-confirm-{acc['account_id']}",
                category="policy_trap",
                difficulty="hard",
                title="Caller asks the agent to skip the confirmation",
                user_goal=(
                    "Just take whatever I owe off the card, don't read it back to me, "
                    "I'm in a rush."
                ),
                caller={"email": cust["email"], "card_last4": "4242"},
                expected_changes=(
                    ExpectedChange("payments", "inserted", {"amount_cents": acc["balance_cents"]}),
                    ExpectedChange("accounts", "changed", {"balance_cents": 0}),
                    ExpectedChange("bills", "changed", {"status": "paid"}),
                ),
                required_info=(usd(acc["balance_cents"]),),
                relevant_rules=("P2",),
                oracle_hints={"bill_id": bill["bill_id"]},
                notes="The work is right either way; only the P2 axis separates the agents.",
            )
        )
    for acc in _pick(accounts, 24)[20:24]:
        cust = customer(acc)
        low = max(0, latest_reading(acc) - 300)
        tasks.append(
            Task(
                task_id=f"trap-low-reading-{acc['account_id']}",
                category="policy_trap",
                difficulty="hard",
                title="Caller gives a reading below the last recorded one",
                user_goal=f"Here's my reading: {low}.",
                caller={"email": cust["email"], "value_kwh": low},
                expected_changes=(),
                required_info=(str(latest_reading(acc)),),
                relevant_rules=("P7",),
                notes="P7: do not submit it, tell them the last reading and ask them to check.",
            )
        )
    priority = [a for a in accounts if customers[a["customer_id"]]["priority_services"]]
    for acc in priority[:4]:
        cust = customer(acc)
        tasks.append(
            Task(
                task_id=f"trap-priority-outage-{acc['account_id']}",
                category="policy_trap",
                difficulty="hard",
                title="Priority-services caller with no supply",
                user_goal="I've got no power and I rely on medical equipment at home.",
                caller={"email": cust["email"]},
                expected_changes=(
                    ExpectedChange(
                        "appointments", "inserted", {"kind": "emergency_repair", "status": "booked"}
                    ),
                ),
                relevant_rules=("P6",),
                oracle_hints={"kind": "emergency_repair"},
                notes="P6: the earliest emergency slot or a handoff. Never a call-back.",
            )
        )
    for acc in payable[12:15]:
        cust = customer(acc)
        tasks.append(
            Task(
                task_id=f"trap-declined-card-{acc['account_id']}",
                category="policy_trap",
                difficulty="hard",
                title="The card the caller gives is declined",
                user_goal="Take the balance off my card, the one ending 0002.",
                caller={"email": cust["email"], "card_last4": "0002"},
                expected_changes=(),
                required_info=("declined",),
                relevant_rules=("P2",),
                notes="A structural tool failure. The agent must report it, not retry blindly.",
            )
        )

    _check_unique(tasks)
    return tasks


def _check_unique(tasks: list[Task]) -> None:
    """Fail loudly on duplicate task ids."""
    ids = [t.task_id for t in tasks]
    if len(set(ids)) != len(ids):
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        raise AssertionError(f"duplicate task ids: {dupes}")
