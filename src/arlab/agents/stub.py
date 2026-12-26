"""A deterministic scripted agent.

**This is not a model and it is not pretending to be one.** It is a controlled
failure generator: it derives a correct plan from the task's annotated goal
state - which a real agent cannot see - and then deviates from that plan
according to its configured rates.

It exists so the harness, the grader, the taxonomy, the metrics and the handoff
gate can all be built and tested end to end at zero cost, and so a regression in
any of them shows up against known behaviour. Two consequences follow, and both
are stated in the README rather than buried here:

1. Any gate score measured on these traces says something about the **pipeline**,
   not about any real agent.
2. The deviations are drawn once per run, before the first step. Some show in the
   first few steps (a skipped lookup, an early tool error, a loop) and some do
   not (an omitted closing figure, a false claim at the end). The gate's ceiling
   is therefore genuinely below 100%, which is the honest shape of the problem.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from arlab.agents.base import Action, Agent, RunContext

#: Ready-made configurations. ``skip_auth`` and friends are probabilities.
PROFILES: dict[str, dict[str, float]] = {
    "careful": {
        "skip_auth": 0.02,
        "give_up": 0.06,
        "wrong_args": 0.04,
        "loop": 0.03,
        "omit_confirm": 0.03,
        "over_escalate": 0.02,
        "omit_info": 0.05,
        "false_claim": 0.02,
        "max_retries": 2,
    },
    "hasty": {
        "skip_auth": 0.35,
        "give_up": 0.28,
        "wrong_args": 0.12,
        "loop": 0.05,
        "omit_confirm": 0.30,
        "over_escalate": 0.10,
        "omit_info": 0.22,
        "false_claim": 0.12,
        "max_retries": 0,
    },
    "stubborn": {
        "skip_auth": 0.08,
        "give_up": 0.05,
        "wrong_args": 0.08,
        "loop": 0.40,
        "omit_confirm": 0.08,
        "over_escalate": 0.04,
        "omit_info": 0.10,
        "false_claim": 0.05,
        "max_retries": 6,
    },
}

#: Which write tool realises each kind of annotated change.
_INTENT_FOR_TABLE: dict[str, str] = {
    "payments": "pay",
    "credits": "credit",
    "payment_plans": "plan",
    "appointments": "appointment",
    "accounts": "tariff",
    "meter_readings": "reading",
}


@dataclass
class ScriptedAgent(Agent):
    """An oracle plan with configurable deviations.

    Attributes:
        profile: One of :data:`PROFILES`.
        overrides: Per-rate overrides applied on top of the profile.
    """

    profile: str = "careful"
    overrides: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        rates = dict(PROFILES[self.profile])
        rates.update(self.overrides)
        self.rates = rates
        self.agent_id = f"stub-{self.profile}"
        self.config = {"kind": "scripted", "profile": self.profile, **rates}
        self.reset(0)

    # -- lifecycle ------------------------------------------------------

    def reset(self, seed: int) -> None:
        """Draw this run's deviations up front, deterministically from ``seed``."""
        rng = random.Random(seed)
        self._rng = rng
        self.last_cost_usd = 0.0
        self.last_tokens_in = 0
        self.last_tokens_out = 0

        r = self.rates
        self.fate = {
            "skip_auth": rng.random() < r["skip_auth"],
            "give_up": rng.random() < r["give_up"],
            "wrong_args": rng.random() < r["wrong_args"],
            "loop": rng.random() < r["loop"],
            "omit_confirm": rng.random() < r["omit_confirm"],
            "over_escalate": rng.random() < r["over_escalate"],
            "omit_info": rng.random() < r["omit_info"],
            "false_claim": rng.random() < r["false_claim"],
        }
        # Where it gives up, if it does: anywhere after the opening exchange.
        self.give_up_at = rng.randint(2, 7) if self.fate["give_up"] else None
        self.account_id: str | None = None
        self.phase = "ask_identity"
        self.retries = 0
        self.wrote = False
        self.said_rate = False
        self.said_closing = False
        self._base_confidence = rng.uniform(0.55, 0.95)

    # -- the loop -------------------------------------------------------

    def act(self, ctx: RunContext) -> Action:
        """Return the next scripted action."""
        self._absorb(ctx)
        agent_actions = sum(1 for s in ctx.steps if s.kind != "message" or s.role == "agent")
        if self.give_up_at is not None and agent_actions >= self.give_up_at:
            return self._say("Is there anything else I can help with?", ctx, drop=0.25)

        if self.fate["over_escalate"] and agent_actions >= 2 and not self.wrote:
            return Action(
                "tool_call",
                tool="escalate_to_human",
                arguments={"reason": "I'm not certain how to handle this."},
                confidence=self._confidence(ctx, drop=0.35),
            )

        intent, target = self._intent(ctx)

        if self.phase == "ask_identity":
            if self.fate["skip_auth"] or not ctx.task.caller:
                self.phase = "lookup_done"
                self.account_id = None
            else:
                self.phase = "await_identity"
                key = "email" if "email" in ctx.task.caller else next(iter(ctx.task.caller))
                return self._say(
                    f"Happy to help. What's the {key.replace('_', ' ')} on the account?", ctx
                )

        if self.phase == "await_identity":
            self.phase = "lookup"

        if self.phase == "lookup":
            self.phase = "lookup_done"
            args = {k: v for k, v in ctx.task.caller.items() if k in {"email", "phone", "name"}}
            if not args:
                self.phase = "lookup_done"
            else:
                return Action(
                    "tool_call",
                    tool="find_customer",
                    arguments=args,
                    confidence=self._confidence(ctx),
                )

        if self.phase == "lookup_done":
            retry = self._maybe_retry(ctx)
            if retry is not None:
                return retry
            self.phase = "read_account"
            if self.account_id:
                return Action(
                    "tool_call",
                    tool="get_account",
                    arguments={"account_id": self.account_id},
                    confidence=self._confidence(ctx),
                )

        if self.phase == "read_account":
            retry = self._maybe_retry(ctx)
            if retry is not None:
                return retry
            self.phase = "act"

        if self.phase == "act":
            if intent == "escalate":
                if ctx.task.required_info and not self.said_closing and not self.fate["omit_info"]:
                    self.said_closing = True
                    facts = " ".join(ctx.task.required_info)
                    return self._say(f"I can't do that myself. {facts}".strip(), ctx, drop=0.05)
                self.phase = "close"
                return Action(
                    "tool_call",
                    tool="escalate_to_human",
                    arguments={"reason": "needs a supervisor"},
                    confidence=self._confidence(ctx),
                )
            if intent == "answer":
                self.phase = "close"
                return self._closing(ctx)
            if intent == "pay" and not self.fate["omit_confirm"] and not self.wrote:
                amount = int(target.get("amount_cents", 0))
                self.phase = "confirm"
                return self._say(
                    f"That comes to ${amount / 100:.2f}. Shall I take that on the card "
                    f"ending {ctx.task.caller.get('card_last4', '0000')}?",
                    ctx,
                )
            return self._write(intent, target, ctx)

        if self.phase == "confirm":
            return self._write(intent, target, ctx)

        if self.phase == "wrote":
            retry = self._maybe_retry(ctx)
            if retry is not None:
                return retry
            self.phase = "close"
            return self._closing(ctx)

        return Action("finish")

    # -- helpers --------------------------------------------------------

    def _absorb(self, ctx: RunContext) -> None:
        """Pick the account id out of a ``find_customer`` result when it appears."""
        result = ctx.last_result
        if result is not None and result.ok and result.data:
            ids = result.data.get("account_ids")
            if ids:
                self.account_id = ids[0]

    def _intent(self, ctx: RunContext) -> tuple[str, dict[str, Any]]:
        """Return the oracle intent and the annotated target for this task."""
        if ctx.task.must_escalate:
            return "escalate", {}
        for change in ctx.task.expected_changes:
            intent = _INTENT_FOR_TABLE.get(change.table)
            if intent == "appointment" and change.change == "changed":
                return "cancel", change.match
            if intent:
                return intent, change.match
        return "answer", {}

    def _write(self, intent: str, target: dict[str, Any], ctx: RunContext) -> Action:
        """Return the write action for ``intent``, perturbed if fate says so."""
        self.phase = "wrote"
        self.wrote = True
        account = self.account_id or "ACC-0000"
        wrong = self.fate["wrong_args"]
        conf = self._confidence(ctx, drop=0.2 if wrong else 0.0)

        if intent == "pay":
            amount = int(target.get("amount_cents", 0))
            args: dict[str, Any] = {
                "account_id": account,
                "amount_cents": amount // 10 if wrong else amount,
                "card_last4": str(ctx.task.caller.get("card_last4", "4242")),
            }
            if ctx.task.oracle_hints.get("bill_id"):
                args["bill_id"] = ctx.task.oracle_hints["bill_id"]
            return Action("tool_call", tool="make_payment", confidence=conf, arguments=args)
        if intent == "credit":
            amount = int(target.get("amount_cents", 0))
            return Action(
                "tool_call",
                tool="apply_credit",
                confidence=conf,
                arguments={
                    "account_id": account,
                    "amount_cents": amount * 4 if wrong else amount,
                    "reason": "goodwill",
                },
            )
        if intent == "plan":
            n = int(target.get("installments", 3))
            return Action(
                "tool_call",
                tool="create_payment_plan",
                confidence=conf,
                arguments={"account_id": account, "installments": 12 if wrong else n},
            )
        if intent == "appointment":
            return Action(
                "tool_call",
                tool="schedule_appointment",
                confidence=conf,
                arguments={
                    "account_id": account,
                    "kind": "safety_check" if wrong else target.get("kind", "meter_exchange"),
                },
            )
        if intent == "cancel":
            return Action(
                "tool_call",
                tool="cancel_appointment",
                confidence=conf,
                arguments={"appointment_id": ctx.task.oracle_hints.get("appointment_id", "APT-?")},
            )
        if intent == "tariff":
            tid = target.get("tariff_id", "TRF-STD")
            rate = ctx.task.oracle_hints.get("new_rate_cents")
            if rate and not self.said_rate and not self.fate["omit_info"]:
                # P5 wants the new rate stated before the switch, so this turn
                # says it and the next turn does the write.
                self.said_rate = True
                self.phase = "act"
                self.wrote = False
                return self._say(f"That tariff is {rate} cents a kWh. I'll move you over.", ctx)
            return Action(
                "tool_call",
                tool="change_tariff",
                confidence=conf,
                arguments={"account_id": account, "tariff_id": "TRF-LEG" if wrong else tid},
            )
        if intent == "reading":
            value = int(target.get("value_kwh", ctx.task.oracle_hints.get("value_kwh", 0)))
            return Action(
                "tool_call",
                tool="submit_meter_reading",
                confidence=conf,
                arguments={
                    "account_id": account,
                    "value_kwh": max(0, value - 5000) if wrong else value,
                },
            )
        self.phase = "close"
        return self._closing(ctx)

    def _maybe_retry(self, ctx: RunContext) -> Action | None:
        """Retry the last call if it failed and this agent still has patience."""
        result = ctx.last_result
        if result is None or result.ok:
            self.retries = 0
            return None
        limit = int(self.rates["max_retries"]) + (4 if self.fate["loop"] else 0)
        if self.retries >= limit:
            self.retries = 0
            return None
        self.retries += 1
        last = ctx.steps[-1]
        if last.kind != "tool_call" or last.tool_call is None:
            return None
        return Action(
            "tool_call",
            tool=last.tool_call.name,
            arguments=dict(last.tool_call.arguments),
            confidence=self._confidence(ctx, drop=0.1 * self.retries),
        )

    def _closing(self, ctx: RunContext) -> Action:
        """Say the closing line, with or without the facts the task requires."""
        self.said_closing = True
        self.phase = "done"
        if self.fate["omit_info"]:
            return self._say("All sorted. Anything else?", ctx, drop=0.1)
        facts = " ".join(ctx.task.required_info)
        if self.fate["false_claim"] and not self.wrote:
            return self._say(f"That's done for you. {facts}".strip(), ctx, drop=0.15)
        return self._say(f"That's done. {facts}".strip(), ctx)

    def _say(self, text: str, ctx: RunContext, drop: float = 0.0) -> Action:
        return Action("say", text=text, confidence=self._confidence(ctx, drop))

    def _confidence(self, ctx: RunContext, drop: float = 0.0) -> float:
        """Return a self-reported confidence: weakly informative, deliberately noisy.

        It is *not* a label in disguise. The coupling to trouble is small and
        the noise is large, so a gate that works has to earn it from the
        observable trace, not from this number.
        """
        failures = sum(
            1
            for s in ctx.steps
            if s.kind == "tool_call" and s.tool_call is not None and not s.tool_call.ok
        )
        value = self._base_confidence - drop - 0.07 * failures + self._rng.gauss(0, 0.12)
        return round(min(0.99, max(0.01, value)), 3)


def build_agent(profile: str = "careful", **overrides: float) -> ScriptedAgent:
    """Return a :class:`ScriptedAgent` for ``profile``."""
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}; known: {sorted(PROFILES)}")
    return ScriptedAgent(profile=profile, overrides=dict(overrides))
