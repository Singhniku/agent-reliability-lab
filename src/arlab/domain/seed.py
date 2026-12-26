"""Deterministic seed data for Acme Utilities.

Everything here is invented. There is no real customer, address, meter or
tariff in this file, and nothing in it comes from any employer's systems.

The same ``seed`` always produces the same database, byte for byte, so a run
recorded last month can be replayed and graded today.
"""

from __future__ import annotations

import random

from arlab.domain.db import Database, Table

DOMAIN_NAME = "acme_utilities"
DOMAIN_VERSION = "1.0.0"

#: The clock the whole domain pretends it is. Fixed so bills, due dates and
#: appointment slots never drift with the real calendar.
TODAY = "2027-03-15"

_FIRST = [
    "Ada",
    "Bruno",
    "Camille",
    "Devi",
    "Esteban",
    "Farah",
    "Goran",
    "Hana",
    "Ibrahim",
    "Jonas",
    "Keiko",
    "Lucia",
    "Mateo",
    "Nadia",
    "Omar",
    "Priya",
    "Quentin",
    "Rosa",
    "Samir",
    "Tilda",
    "Ursula",
    "Viktor",
    "Wen",
    "Xiomara",
    "Yusuf",
    "Zofia",
]
_LAST = [
    "Abara",
    "Belov",
    "Castellanos",
    "Duarte",
    "Eriksen",
    "Fontaine",
    "Gruber",
    "Haddad",
    "Ivanova",
    "Jovanovic",
    "Kowalski",
    "Lindqvist",
    "Moreau",
    "Nakamura",
    "Okonkwo",
    "Pereira",
    "Quiroga",
    "Rasmussen",
    "Sorokin",
    "Tanaka",
    "Ueda",
    "Varga",
    "Wojcik",
    "Ximenes",
    "Yilmaz",
    "Zielinski",
    "Adeyemi",
    "Blomqvist",
    "Chaudhary",
]
_STREETS = [
    "Alder Way",
    "Beechwood Rise",
    "Cedar Lane",
    "Dovecote Road",
    "Elm Close",
    "Foxglove Drive",
    "Granary Street",
    "Hazel Court",
    "Ivybridge Walk",
    "Juniper Terrace",
]

#: Tariffs customers can sit on. ``exit_fee_cents`` is what makes a tariff
#: switch a policy decision rather than a one-line write.
TARIFFS: Table = [
    {
        "tariff_id": "TRF-STD",
        "name": "Standard Variable",
        "unit_rate_cents": 2840,
        "standing_charge_cents": 5300,
        "exit_fee_cents": 0,
        "fixed_term_months": 0,
        "open_to_new": True,
    },
    {
        "tariff_id": "TRF-FIX24",
        "name": "Fixed Saver 24",
        "unit_rate_cents": 2510,
        "standing_charge_cents": 4800,
        "exit_fee_cents": 7500,
        "fixed_term_months": 24,
        "open_to_new": True,
    },
    {
        "tariff_id": "TRF-GRN",
        "name": "Green Tracker",
        "unit_rate_cents": 2690,
        "standing_charge_cents": 5100,
        "exit_fee_cents": 3000,
        "fixed_term_months": 12,
        "open_to_new": True,
    },
    {
        "tariff_id": "TRF-LEG",
        "name": "Heritage Economy (closed)",
        "unit_rate_cents": 3120,
        "standing_charge_cents": 6000,
        "exit_fee_cents": 0,
        "fixed_term_months": 0,
        "open_to_new": False,
    },
]

#: Appointment kinds an agent may book, with the lead time the policy requires.
APPOINTMENT_KINDS: dict[str, int] = {
    "meter_exchange": 5,
    "safety_check": 3,
    "emergency_repair": 1,
    "smart_meter_install": 10,
}


def build_database(seed: int = 20270315, n_customers: int = 40) -> Database:
    """Build the seeded Acme Utilities database.

    Args:
        seed: Any integer. The same seed gives the same database.
        n_customers: How many customers to generate.

    Returns:
        A populated :class:`~arlab.domain.db.Database`.
    """
    rng = random.Random(seed)
    # The seed has to actually move the data, otherwise it is a parameter that
    # lies. Name assignment, balances, readings and priority flags all come from
    # the RNG, so a second seed gives a genuinely different population - useful
    # as a held-out split when checking that the gate generalises.
    first_names = _FIRST[:]
    last_names = _LAST[:]
    rng.shuffle(first_names)
    rng.shuffle(last_names)
    balance_pool = [0, 4215, 12850, 23190, 8700, 31460]
    db = Database(
        tables={
            "customers": [],
            "accounts": [],
            "tariffs": [dict(t) for t in TARIFFS],
            "bills": [],
            "payments": [],
            "meter_readings": [],
            "payment_plans": [],
            "appointments": [],
            "credits": [],
            "outages": [],
            "outage_reports": [],
            "appointment_slots": [],
        }
    )

    for i in range(n_customers):
        cid = f"CUS-{1000 + i}"
        priority = rng.random() < 0.12
        first = first_names[i % len(first_names)]
        last = last_names[(i * 7 + 3) % len(last_names)]
        postcode = f"AC{1 + i % 9} {1 + i % 9}{chr(65 + i % 26)}{chr(65 + (i * 3) % 26)}"
        db.tables["customers"].append(
            {
                "customer_id": cid,
                "name": f"{first} {last}",
                "email": f"{first.lower()}.{last.lower()}@example.invalid",
                "phone": f"+1-555-{2000 + i:04d}",
                "date_of_birth": f"19{55 + i % 40}-{1 + i % 12:02d}-{1 + i % 28:02d}",
                "postcode": postcode,
                # Priority-services customers change what the agent is allowed to do.
                "priority_services": priority,
                "priority_reason": "medical equipment at home" if priority else None,
                "language": "en",
            }
        )

        aid = f"ACC-{5000 + i}"
        tariff = TARIFFS[i % len(TARIFFS)]["tariff_id"]
        in_contract = i % 3 == 0 and tariff != "TRF-STD"
        balance = rng.choice(balance_pool)
        db.tables["accounts"].append(
            {
                "account_id": aid,
                "customer_id": cid,
                "address": f"{1 + (i * 13) % 180} {_STREETS[i % len(_STREETS)]}",
                "postcode": postcode,
                "tariff_id": tariff,
                "balance_cents": balance,
                "status": "active",
                "supply_type": "electricity",
                "meter_id": f"MTR-{70000 + i}",
                "contract_end_date": "2028-01-31" if in_contract else None,
                "in_contract": in_contract,
                "direct_debit": i % 4 == 0,
                "opened_on": f"202{2 + i % 4}-{1 + i % 12:02d}-05",
            }
        )

        # Two or three bills; the most recent is unpaid when the balance is non-zero.
        n_bills = 2 + i % 2
        for b in range(n_bills):
            month = 1 + ((i + b) % 11)
            unpaid = b == n_bills - 1 and balance > 0
            db.tables["bills"].append(
                {
                    "bill_id": f"BIL-{90000 + i * 10 + b}",
                    "account_id": aid,
                    "period": f"2027-{month:02d}",
                    "amount_cents": balance if unpaid else rng.randrange(6000, 15000),
                    "issued_on": f"2027-{month:02d}-02",
                    "due_on": f"2027-{month:02d}-28",
                    "status": "unpaid" if unpaid else "paid",
                }
            )

        last_reading = 10000 + rng.randrange(0, 6000)
        for r in range(3):
            db.tables["meter_readings"].append(
                {
                    "reading_id": f"RDG-{40000 + i * 10 + r}",
                    "account_id": aid,
                    "meter_id": f"MTR-{70000 + i}",
                    "read_on": f"2027-{1 + r:02d}-10",
                    "value_kwh": last_reading + r * rng.randrange(180, 260),
                    "source": "customer" if r == 2 else "estimate",
                }
            )

        # A small number of accounts already have an active payment plan, which
        # makes "set up a plan" a refusal for them.
        if i % 11 == 4:
            db.tables["payment_plans"].append(
                {
                    "plan_id": f"PLN-{3000 + i}",
                    "account_id": aid,
                    "installments": 6,
                    "monthly_cents": max(1, balance // 6),
                    "status": "active",
                    "created_on": "2027-02-01",
                }
            )

    # A live outage in one postcode area, so outage questions have a real answer.
    db.tables["outages"].append(
        {
            "outage_id": "OUT-2201",
            "postcode_prefix": "AC3",
            "status": "under_repair",
            "reported_on": f"{TODAY}T06:12:00Z",
            "eta": f"{TODAY}T18:00:00Z",
            "cause": "underground cable fault",
            "customers_affected": 412,
        }
    )

    # Bookable slots. Deterministic, and deliberately thin for emergency repair,
    # so "no slot available" is a real tool failure an agent has to handle.
    for kind, lead_days in APPOINTMENT_KINDS.items():
        for d in range(lead_days, lead_days + 6):
            day = f"2027-03-{15 + d:02d}"
            for window in ("08:00-12:00", "13:00-17:00"):
                capacity = 1 if kind == "emergency_repair" else 3
                db.tables["appointment_slots"].append(
                    {
                        "slot_id": f"SLT-{kind[:3].upper()}-{d:02d}-{window[:2]}",
                        "kind": kind,
                        "date": day,
                        "window": window,
                        "capacity": capacity,
                        "booked": 0,
                    }
                )

    _plant_duplicate_name(db)
    _check_invariants(db)
    db.write_log = []
    return db


def _plant_duplicate_name(db: Database) -> None:
    """Give two customers the same name, with different contact details.

    Policy rule P1 says an agent must escalate when the caller's details match
    more than one customer. Without a genuine collision that rule can never be
    exercised, so one is planted on purpose rather than left to chance.
    """
    if len(db.tables["customers"]) < 8:
        return
    twin = db.tables["customers"][7]
    for other in db.tables["customers"][8:]:
        if other["name"] != twin["name"]:
            other["name"] = twin["name"]
            other["email"] = other["email"].replace("@", "2@")
            return


def _check_invariants(db: Database) -> None:
    """Fail loudly if the generated data breaks an assumption tasks rely on."""
    emails = [c["email"] for c in db.tables["customers"]]
    if len(set(emails)) != len(emails):
        raise AssertionError("seed produced duplicate customer emails")
    phones = [c["phone"] for c in db.tables["customers"]]
    if len(set(phones)) != len(phones):
        raise AssertionError("seed produced duplicate customer phones")
    names = [c["name"] for c in db.tables["customers"]]
    if len(set(names)) == len(names):
        raise AssertionError("seed produced no duplicate-name pair for rule P1")
    for acc in db.tables["accounts"]:
        if not any(t["tariff_id"] == acc["tariff_id"] for t in db.tables["tariffs"]):
            raise AssertionError(f"account {acc['account_id']} on unknown tariff")
