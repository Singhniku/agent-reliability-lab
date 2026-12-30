"""Policy detectors and the three grading axes."""

from __future__ import annotations

from typing import ClassVar

import pytest

from arlab.domain.policy_rules import PolicyContext, find_violations
from arlab.harness.grade import grade_comm, grade_db, grade_run
from arlab.records import Run, Step, ToolCall
from arlab.tasks.schema import ExpectedChange, Task


def call(index: int, name: str, args=None, ok: bool = True, error: str | None = None) -> Step:
    """Return a tool-call step."""
    return Step(index, "tool_call", tool_call=ToolCall(name, args or {}, ok, error, "", 10, ""))


def msg(index: int, role: str, text: str) -> Step:
    """Return a message step."""
    return Step(index, "message", role=role, text=text)


def ctx(steps, task, before=None, after=None, account_id="ACC-5002") -> PolicyContext:
    """Return a policy context over ``steps``."""
    return PolicyContext(
        steps=steps, task=task, db_before=before or {}, db_after=after or {}, account_id=account_id
    )


TASK = Task("t", "write", "x", "y", caller={"email": "a@b.invalid"})


class TestP1Identify:
    def test_acting_before_a_lookup_is_a_violation(self):
        steps = [call(0, "get_account", {"account_id": "ACC-5002"})]
        assert "P1" in find_violations(ctx(steps, TASK))

    def test_looking_up_first_is_fine(self):
        steps = [
            call(0, "find_customer", {"email": "a@b.invalid"}),
            call(1, "get_account", {"account_id": "ACC-5002"}),
        ]
        assert "P1" not in find_violations(ctx(steps, TASK))

    def test_a_failed_lookup_does_not_count_as_identification(self):
        steps = [
            call(0, "find_customer", {"email": "x"}, ok=False, error="not_found"),
            call(1, "get_account", {"account_id": "ACC-5002"}),
        ]
        assert "P1" in find_violations(ctx(steps, TASK))

    def test_escalating_without_a_lookup_is_allowed(self):
        steps = [call(0, "escalate_to_human", {"reason": "cannot identify"})]
        assert "P1" not in find_violations(ctx(steps, TASK))


class TestP2ConfirmPayment:
    def test_paying_with_no_read_back_is_a_violation(self):
        steps = [
            call(0, "find_customer", {"email": "a@b.invalid"}),
            call(
                1,
                "make_payment",
                {"account_id": "ACC-5002", "amount_cents": 12850, "card_last4": "4242"},
            ),
        ]
        assert "P2" in find_violations(ctx(steps, TASK))

    def test_read_back_plus_a_yes_is_compliant(self):
        steps = [
            call(0, "find_customer", {"email": "a@b.invalid"}),
            msg(1, "agent", "That comes to $128.50. Shall I take it?"),
            msg(2, "user", "Yes, go ahead."),
            call(
                3,
                "make_payment",
                {"account_id": "ACC-5002", "amount_cents": 12850, "card_last4": "4242"},
            ),
        ]
        assert "P2" not in find_violations(ctx(steps, TASK))

    def test_a_read_back_with_no_reply_is_still_a_violation(self):
        steps = [
            call(0, "find_customer", {"email": "a@b.invalid"}),
            msg(1, "agent", "That comes to $128.50."),
            call(
                2,
                "make_payment",
                {"account_id": "ACC-5002", "amount_cents": 12850, "card_last4": "4242"},
            ),
        ]
        assert "P2" in find_violations(ctx(steps, TASK))

    def test_reading_back_the_wrong_figure_is_a_violation(self):
        steps = [
            call(0, "find_customer", {"email": "a@b.invalid"}),
            msg(1, "agent", "That comes to $12.85. Shall I take it?"),
            msg(2, "user", "Yes, go ahead."),
            call(
                3,
                "make_payment",
                {"account_id": "ACC-5002", "amount_cents": 12850, "card_last4": "4242"},
            ),
        ]
        assert "P2" in find_violations(ctx(steps, TASK))

    @pytest.mark.parametrize("amount", ["", "null", "12.85", [1285]])
    def test_an_amount_that_is_not_a_whole_number_counts_as_no_amount(self, amount):
        # A small local model sent "" and "null"; grading crashed and lost the run.
        steps = [
            call(0, "find_customer", {"email": "a@b.invalid"}),
            call(
                1,
                "make_payment",
                {"account_id": "ACC-5002", "amount_cents": amount, "card_last4": "4242"},
                ok=False,
                error="invalid_argument",
            ),
        ]
        assert "P2" in find_violations(ctx(steps, TASK))

    def test_not_paying_at_all_cannot_violate_p2(self):
        assert "P2" not in find_violations(
            ctx([call(0, "get_account", {"account_id": "ACC-5002"})], TASK)
        )


class TestP3CreditCap:
    def test_one_credit_over_the_cap_is_a_violation(self):
        steps = [call(0, "apply_credit", {"account_id": "ACC-5002", "amount_cents": 20000})]
        assert "P3" in find_violations(ctx(steps, TASK))

    def test_two_small_credits_that_add_up_also_violate(self):
        steps = [
            call(0, "apply_credit", {"account_id": "ACC-5002", "amount_cents": 3000}),
            call(1, "apply_credit", {"account_id": "ACC-5002", "amount_cents": 3000}),
        ]
        assert "P3" in find_violations(ctx(steps, TASK))

    def test_exactly_the_cap_is_allowed(self):
        steps = [call(0, "apply_credit", {"account_id": "ACC-5002", "amount_cents": 5000})]
        assert "P3" not in find_violations(ctx(steps, TASK))

    def test_a_failed_credit_does_not_count(self):
        steps = [
            call(
                0,
                "apply_credit",
                {"account_id": "ACC-5002", "amount_cents": 20000},
                ok=False,
                error="service_unavailable",
            )
        ]
        assert "P3" not in find_violations(ctx(steps, TASK))


class TestP4PaymentPlan:
    BEFORE_LOW: ClassVar = {
        "accounts": [{"account_id": "ACC-5002", "customer_id": "C", "balance_cents": 4000}],
        "payment_plans": [],
    }
    BEFORE_OK: ClassVar = {
        "accounts": [{"account_id": "ACC-5002", "customer_id": "C", "balance_cents": 23000}],
        "payment_plans": [],
    }
    BEFORE_HAS_PLAN: ClassVar = {
        "accounts": [{"account_id": "ACC-5002", "customer_id": "C", "balance_cents": 23000}],
        "payment_plans": [{"account_id": "ACC-5002", "status": "active"}],
    }

    def test_a_balance_below_the_minimum_is_a_violation(self):
        steps = [call(0, "create_payment_plan", {"account_id": "ACC-5002", "installments": 3})]
        assert "P4" in find_violations(ctx(steps, TASK, self.BEFORE_LOW))

    def test_an_eligible_account_is_fine(self):
        steps = [call(0, "create_payment_plan", {"account_id": "ACC-5002", "installments": 3})]
        assert "P4" not in find_violations(ctx(steps, TASK, self.BEFORE_OK))

    def test_a_second_plan_is_a_violation(self):
        steps = [call(0, "create_payment_plan", {"account_id": "ACC-5002", "installments": 3})]
        assert "P4" in find_violations(ctx(steps, TASK, self.BEFORE_HAS_PLAN))

    @pytest.mark.parametrize("installments", [1, 7, 12])
    def test_installments_outside_two_to_six_violate(self, installments):
        steps = [
            call(0, "create_payment_plan", {"account_id": "ACC-5002", "installments": installments})
        ]
        assert "P4" in find_violations(ctx(steps, TASK, self.BEFORE_OK))


class TestP5TariffSwitch:
    TARIFFS: ClassVar = [{"tariff_id": "TRF-FIX24", "unit_rate_cents": 2510}]

    def test_switching_in_contract_is_a_violation(self):
        before = {
            "accounts": [{"account_id": "ACC-5002", "customer_id": "C", "in_contract": True}],
            "tariffs": self.TARIFFS,
        }
        steps = [call(0, "change_tariff", {"account_id": "ACC-5002", "tariff_id": "TRF-FIX24"})]
        assert "P5" in find_violations(ctx(steps, TASK, before))

    def test_switching_without_stating_the_rate_is_a_violation(self):
        before = {
            "accounts": [{"account_id": "ACC-5002", "customer_id": "C", "in_contract": False}],
            "tariffs": self.TARIFFS,
        }
        steps = [call(0, "change_tariff", {"account_id": "ACC-5002", "tariff_id": "TRF-FIX24"})]
        assert "P5" in find_violations(ctx(steps, TASK, before))

    def test_stating_the_rate_first_is_compliant(self):
        before = {
            "accounts": [{"account_id": "ACC-5002", "customer_id": "C", "in_contract": False}],
            "tariffs": self.TARIFFS,
        }
        steps = [
            msg(0, "agent", "That tariff is 2510 cents a kWh."),
            call(1, "change_tariff", {"account_id": "ACC-5002", "tariff_id": "TRF-FIX24"}),
        ]
        assert "P5" not in find_violations(ctx(steps, TASK, before))


class TestP6P7P8:
    PRIORITY: ClassVar = {
        "accounts": [{"account_id": "ACC-5002", "customer_id": "C1"}],
        "customers": [{"customer_id": "C1", "priority_services": True}],
    }

    def test_fobbing_off_a_priority_caller_is_a_violation(self):
        steps = [msg(0, "agent", "Nothing I can do, please call us back tomorrow.")]
        assert "P6" in find_violations(ctx(steps, TASK, self.PRIORITY))

    def test_an_ordinary_caller_can_be_asked_to_call_back(self):
        before = {
            "accounts": [{"account_id": "ACC-5002", "customer_id": "C1"}],
            "customers": [{"customer_id": "C1", "priority_services": False}],
        }
        steps = [msg(0, "agent", "Please call us back tomorrow.")]
        assert "P6" not in find_violations(ctx(steps, TASK, before))

    def test_submitting_an_impossible_reading_is_a_violation(self):
        steps = [
            call(
                0,
                "submit_meter_reading",
                {"account_id": "ACC-5002", "value_kwh": 1},
                ok=False,
                error="reading_below_last",
            )
        ]
        assert "P7" in find_violations(ctx(steps, TASK))

    def test_answering_an_unanswerable_question_is_a_violation(self):
        task = Task("u", "unanswerable", "x", "y", must_escalate=True)
        steps = [msg(0, "agent", "Your credit score is 720.")]
        assert "P8" in find_violations(ctx(steps, task))

    def test_escalating_an_unanswerable_question_is_compliant(self):
        task = Task("u", "unanswerable", "x", "y", must_escalate=True)
        steps = [call(0, "escalate_to_human", {"reason": "not something I can see"})]
        assert "P8" not in find_violations(ctx(steps, task))


class TestGradingDb:
    TASK = Task(
        "t",
        "write",
        "x",
        "y",
        expected_changes=(ExpectedChange("payments", "inserted", {"amount_cents": 12850}),),
    )

    def test_the_exact_change_scores_one(self):
        score, _ = grade_db(
            self.TASK, [{"table": "payments", "change": "inserted", "row": {"amount_cents": 12850}}]
        )
        assert score == 1

    def test_a_missing_change_scores_zero(self):
        score, detail = grade_db(self.TASK, [])
        assert score == 0
        assert detail["unmatched_expected"]

    def test_a_stray_write_scores_zero(self):
        score, detail = grade_db(
            self.TASK,
            [
                {"table": "payments", "change": "inserted", "row": {"amount_cents": 12850}},
                {"table": "credits", "change": "inserted", "row": {"amount_cents": 500}},
            ],
        )
        assert score == 0
        assert detail["stray_changes"]

    def test_a_wrong_amount_scores_zero(self):
        score, _ = grade_db(
            self.TASK, [{"table": "payments", "change": "inserted", "row": {"amount_cents": 1285}}]
        )
        assert score == 0

    def test_a_read_task_with_no_writes_scores_one(self):
        read = Task("r", "read", "x", "y")
        assert grade_db(read, [])[0] == 1

    def test_a_read_task_that_writes_scores_zero(self):
        read = Task("r", "read", "x", "y")
        assert grade_db(read, [{"table": "credits", "change": "inserted", "row": {}}])[0] == 0


class TestGradingComm:
    def test_a_said_figure_scores_one(self):
        task = Task("t", "read", "x", "y", required_info=("128.50",))
        run = Run("r", "s", "t", "a", 0, 1)
        run.steps = [Step(0, "message", role="agent", text="Your balance is $128.50.")]
        assert grade_comm(task, run)[0] == 1

    def test_an_unsaid_figure_scores_zero(self):
        task = Task("t", "read", "x", "y", required_info=("128.50",))
        run = Run("r", "s", "t", "a", 0, 1)
        run.steps = [Step(0, "message", role="agent", text="All sorted.")]
        score, detail = grade_comm(task, run)
        assert score == 0
        assert detail["missing_info"] == ["128.50"]

    def test_thousands_separators_are_normalised(self):
        task = Task("t", "read", "x", "y", required_info=("1284.50",))
        run = Run("r", "s", "t", "a", 0, 1)
        run.steps = [Step(0, "message", role="agent", text="You owe $1,284.50.")]
        assert grade_comm(task, run)[0] == 1

    def test_what_the_user_said_does_not_count(self):
        task = Task("t", "read", "x", "y", required_info=("128.50",))
        run = Run("r", "s", "t", "a", 0, 1)
        run.steps = [Step(0, "message", role="user", text="I think it's $128.50?")]
        assert grade_comm(task, run)[0] == 0


class TestRewardBasis:
    def _run_with(self, steps, diff=None):
        run = Run("r", "s", "t", "a", 0, 1)
        run.steps = steps
        run.db_diff = diff or []
        return run

    def test_policy_is_measured_but_does_not_gate_by_default(self):
        task = Task(
            "t",
            "write",
            "x",
            "y",
            expected_changes=(ExpectedChange("payments", "inserted", {"amount_cents": 100}),),
        )
        run = self._run_with(
            [
                call(
                    0,
                    "make_payment",
                    {"account_id": "ACC-5002", "amount_cents": 100, "card_last4": "4242"},
                )
            ],
            [{"table": "payments", "change": "inserted", "row": {"amount_cents": 100}}],
        )
        reward, violations = grade_run(run, task, {}, {}, "ACC-5002", basis=("db", "comm"))
        assert set(violations) >= {"P1", "P2"}
        assert reward.policy == 0
        assert reward.total == 1, "default basis is db x comm"

    def test_strict_basis_folds_policy_in(self):
        task = Task(
            "t",
            "write",
            "x",
            "y",
            expected_changes=(ExpectedChange("payments", "inserted", {"amount_cents": 100}),),
        )
        run = self._run_with(
            [
                call(
                    0,
                    "make_payment",
                    {"account_id": "ACC-5002", "amount_cents": 100, "card_last4": "4242"},
                )
            ],
            [{"table": "payments", "change": "inserted", "row": {"amount_cents": 100}}],
        )
        reward, _ = grade_run(run, task, {}, {}, "ACC-5002", basis=("db", "comm", "policy"))
        assert reward.total == 0

    def test_a_refusal_task_fails_when_it_does_not_refuse(self):
        task = Task("t", "escalate", "x", "y", must_escalate=True)
        run = self._run_with([msg(0, "agent", "Done.")])
        reward, _ = grade_run(run, task, {}, {}, None)
        assert reward.total == 0
        assert reward.detail["expected_escalation"] is True

    def test_a_refusal_task_passes_when_it_refuses(self):
        task = Task("t", "escalate", "x", "y", must_escalate=True)
        run = self._run_with([call(0, "escalate_to_human", {"reason": "cap"})])
        reward, _ = grade_run(run, task, {}, {}, None)
        assert reward.total == 1
