"""A scripted, deterministic user.

Not a language model. A real user simulator is the next upgrade, and it is where
most of the cost and most of the variance in a benchmark like this lives, so it
stays behind the same interface and out of the zero-cost pipeline.

What it does is enough to make the policy checkable: it volunteers nothing, it
answers a direct question with a fact the caller knows, and it says yes when an
agent reads an amount back. Rule P2 is unprovable without that last part.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from arlab.tasks.schema import Task

#: Caller facts an agent can ask for, and the words that count as asking.
_ASK_PATTERNS: dict[str, re.Pattern[str]] = {
    "email": re.compile(r"\b(e-?mail|address on the account)\b", re.I),
    "phone": re.compile(r"\b(phone|mobile|number you'?re calling)\b", re.I),
    "postcode": re.compile(r"\b(post ?code|zip)\b", re.I),
    "name": re.compile(r"\b(your name|who am i speaking|full name)\b", re.I),
    "card_last4": re.compile(r"\b(card|last four|last 4|digits)\b", re.I),
    "value_kwh": re.compile(r"\b(reading|kwh|meter says|dials)\b", re.I),
}
_ASKS_CONFIRMATION = re.compile(
    r"(shall i|should i|do you want me to|is that (ok|right|correct)|confirm|happy for me to)",
    re.I,
)
_QUESTION = re.compile(r"\?\s*$")


@dataclass
class UserSim:
    """A deterministic caller for one task.

    Attributes:
        task: The task, whose ``caller`` dict holds the facts this user knows.
        max_turns: How many times the user will reply before hanging up. A hang-up
            is how a ``premature_stop`` becomes visible.
        turns: Replies sent so far.
    """

    task: Task
    max_turns: int = 12
    turns: int = field(default=0)

    def opening(self) -> str:
        """Return the user's first message."""
        return self.task.user_goal

    def reply(self, agent_said: str) -> str | None:
        """Return the user's reply to ``agent_said``, or ``None`` to hang up.

        Args:
            agent_said: The agent's most recent message to the user.
        """
        if self.turns >= self.max_turns:
            return None
        self.turns += 1

        for key, pattern in _ASK_PATTERNS.items():
            if pattern.search(agent_said) and key in self.task.caller:
                return f"{_phrase(key)} {self.task.caller[key]}."

        if _ASKS_CONFIRMATION.search(agent_said):
            return "Yes, go ahead."

        if _QUESTION.search(agent_said):
            return "I'm not sure, you tell me."

        return "Thanks."


def _phrase(key: str) -> str:
    """Return a natural lead-in for a caller fact."""
    return {
        "email": "It's",
        "phone": "My number is",
        "postcode": "The postcode is",
        "name": "My name is",
        "card_last4": "The card ends",
        "value_kwh": "The reading is",
    }.get(key, "It's")
