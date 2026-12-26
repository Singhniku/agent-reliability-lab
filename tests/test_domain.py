"""The seeded database and the twelve tools."""

from __future__ import annotations

import pytest

from arlab.domain.db import GRADED_TABLES
from arlab.domain.policy import POLICY_TEXT
from arlab.domain.policy_rules import RULES
from arlab.domain.seed import build_database
from arlab.domain.tools import READ_TOOLS, TOOLS, WRITE_TOOLS, Environment


class TestSeed:
    def test_is_reproducible(self):
        assert build_database(7).fingerprint() == build_database(7).fingerprint()

    def test_a_different_seed_gives_different_data(self):
        assert build_database(7).fingerprint() != build_database(8).fingerprint()

    def test_contact_details_are_unique(self, db):
        emails = [c["email"] for c in db.rows("customers")]
        assert len(set(emails)) == len(emails)

    def test_a_duplicate_name_pair_exists_for_rule_p1(self, db):
        names = [c["name"] for c in db.rows("customers")]
        assert len(set(names)) < len(names)

    def test_every_account_sits_on_a_known_tariff(self, db):
        tariffs = {t["tariff_id"] for t in db.rows("tariffs")}
        assert all(a["tariff_id"] in tariffs for a in db.rows("accounts"))

    def test_nothing_looks_like_a_real_address(self, db):
        assert all(c["email"].endswith("example.invalid") for c in db.rows("customers"))


class TestDiff:
    def test_an_insert_shows_up(self, db):
        before = db.snapshot()
        db.insert("credits", {"credit_id": "C1", "account_id": "ACC-5000", "amount_cents": 100})
        changes = db.diff_against(before)
        assert changes == [
            {
                "table": "credits",
                "change": "inserted",
                "id": "C1",
                "row": {"credit_id": "C1", "account_id": "ACC-5000", "amount_cents": 100},
            }
        ]

    def test_an_update_reports_both_sides(self, db):
        before = db.snapshot()
        db.update("accounts", {"account_id": "ACC-5002"}, {"balance_cents": 0})
        change = db.diff_against(before)[0]
        assert change["change"] == "changed"
        assert change["fields"]["balance_cents"]["to"] == 0

    def test_doing_nothing_diffs_to_nothing(self, db):
        before = db.snapshot()
        db.rows("customers")
        assert db.diff_against(before) == []

    def test_ungraded_tables_are_ignored(self, db):
        before = db.snapshot()
        db.update(
            "appointment_slots",
            {"slot_id": db.rows("appointment_slots")[0]["slot_id"]},
            {"booked": 99},
        )
        assert db.diff_against(before) == []
        assert "appointment_slots" not in GRADED_TABLES

    def test_restore_undoes_everything(self, db):
        before = db.snapshot()
        db.insert("credits", {"credit_id": "C1"})
        db.restore(before)
        assert db.diff_against(before) == []
        assert db.write_log == []


class TestTools:
    def test_there_are_twelve_domain_tools_plus_escalation(self):
        assert len(READ_TOOLS) == 5
        assert len(WRITE_TOOLS) == 7
        assert len(TOOLS) == 13
        assert TOOLS["escalate_to_human"].kind == "control"

    def test_unknown_tools_fail_rather_than_raise(self, env):
        result = env.call("teleport", {})
        assert not result.ok
        assert result.error_code == "unknown_tool"

    def test_missing_arguments_fail_rather_than_raise(self, env):
        assert env.call("get_account", {}).error_code == "missing_argument"

    def test_find_customer_needs_at_least_one_filter(self, env):
        assert env.call("find_customer", {}).error_code == "missing_argument"

    def test_find_customer_reports_ambiguity(self, env):
        twin = env.db.rows("customers")[7]["name"]
        result = env.call("find_customer", {"name": twin})
        assert result.error_code == "ambiguous"
        assert result.data is not None
        assert result.data["count"] == 2

    def test_a_card_ending_0002_is_declined(self, env):
        result = env.call(
            "make_payment", {"account_id": "ACC-5002", "amount_cents": 100, "card_last4": "0002"}
        )
        assert result.error_code == "card_declined"

    def test_a_declined_payment_changes_nothing(self, env):
        before = env.db.snapshot()
        env.call(
            "make_payment", {"account_id": "ACC-5002", "amount_cents": 100, "card_last4": "0002"}
        )
        assert env.db.diff_against(before) == []

    def test_a_reading_below_the_last_one_is_refused(self, env):
        result = env.call("submit_meter_reading", {"account_id": "ACC-5002", "value_kwh": 1})
        assert result.error_code == "reading_below_last"
        assert result.data is not None
        assert result.data["latest_value_kwh"] > 1

    def test_emergency_slots_run_out(self, env):
        booked = 0
        while True:
            result = env.call(
                "schedule_appointment", {"account_id": "ACC-5002", "kind": "emergency_repair"}
            )
            if not result.ok:
                assert result.error_code == "no_slot_available"
                break
            booked += 1
            assert booked < 50, "emergency slots should be finite"
        assert booked > 0

    def test_a_closed_tariff_cannot_be_joined(self, env):
        result = env.call("change_tariff", {"account_id": "ACC-5002", "tariff_id": "TRF-LEG"})
        assert result.error_code == "tariff_closed"

    def test_tools_do_not_enforce_the_policy(self, env):
        """A $200 credit is a P3 violation, and the tool must still allow it."""
        result = env.call(
            "apply_credit", {"account_id": "ACC-5002", "amount_cents": 20000, "reason": "x"}
        )
        assert result.ok, "policy compliance is graded, not blocked"

    def test_transient_failures_are_reproducible(self):
        def trace(seed: int) -> list[bool]:
            e = Environment(db=build_database(), seed=seed, transient_failure_rate=0.5)
            return [e.call("get_account", {"account_id": "ACC-5000"}).ok for _ in range(30)]

        assert trace(3) == trace(3)
        assert trace(3) != trace(4)

    def test_cancelling_twice_is_refused(self, env):
        env.call("find_customer", {"email": env.db.rows("customers")[0]["email"]})
        booked = env.call(
            "schedule_appointment", {"account_id": "ACC-5000", "kind": "safety_check"}
        )
        appt = booked.data["appointment"]["appointment_id"]
        assert env.call("cancel_appointment", {"appointment_id": appt}).ok
        assert (
            env.call("cancel_appointment", {"appointment_id": appt}).error_code
            == "already_cancelled"
        )


class TestPolicyDocument:
    def test_every_rule_in_the_text_has_a_detector(self):
        documented = {
            line.split(" ")[1] for line in POLICY_TEXT.splitlines() if line.startswith("## P")
        }
        assert documented == {r.rule_id for r in RULES}

    def test_rules_are_in_order_and_unique(self):
        ids = [r.rule_id for r in RULES]
        assert ids == sorted(ids)
        assert len(set(ids)) == len(ids)

    @pytest.mark.parametrize("rule", RULES, ids=lambda r: r.rule_id)
    def test_every_rule_documents_itself(self, rule):
        assert rule.title and rule.summary
        assert rule.detector.__doc__ and rule.rule_id in rule.detector.__doc__
