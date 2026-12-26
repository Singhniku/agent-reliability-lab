"""Task definitions and the annotated goal state the grader compares against.

A task is graded on three axes, kept separate on purpose:

``db``
    The row-level changes the run made match the annotated goal state exactly -
    every expected change present, and no change that was not expected.
``comm``
    Every string in ``required_info`` appears in what the agent said to the user.
``policy``
    No rule in ``policy.md`` was broken (detected from the trace, not enforced
    by the tools).

Which axes gate the reward is configurable. The default, ``("db", "comm")``,
follows tau-bench's ``r = r_action x r_output`` (arxiv.org/abs/2406.12045, read
2026-12-26); ``policy`` is always measured and reported, and ``strict`` mode
folds it into the reward too.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

ChangeKind = Literal["inserted", "changed", "removed"]
Category = Literal["read", "write", "escalate", "unanswerable", "policy_trap"]

#: The default reward basis, matching tau-bench.
DEFAULT_REWARD_BASIS: tuple[str, ...] = ("db", "comm")
#: Reward basis that also requires clean policy compliance.
STRICT_REWARD_BASIS: tuple[str, ...] = ("db", "comm", "policy")


@dataclass(frozen=True)
class ExpectedChange:
    """One row-level change the annotated goal state requires.

    Attributes:
        table: Which table the change is in.
        change: ``inserted``, ``changed`` or ``removed``.
        match: Field constraints. For ``inserted`` and ``removed`` these are a
            subset of the row's fields; for ``changed`` they are the field's
            expected **new** value. Generated ids are never constrained, so a
            task does not break when a row id scheme changes.
    """

    table: str
    change: ChangeKind
    match: dict[str, Any] = field(default_factory=dict)

    def matches(self, actual: dict[str, Any]) -> bool:
        """Return whether ``actual`` (a diff record) satisfies this constraint."""
        if actual.get("table") != self.table or actual.get("change") != self.change:
            return False
        if self.change == "changed":
            fields = actual.get("fields", {})
            return all(
                key in fields and fields[key].get("to") == want for key, want in self.match.items()
            )
        row = actual.get("row", {})
        return all(row.get(key) == want for key, want in self.match.items())

    def to_json(self) -> dict[str, Any]:
        """Return the constraint as a JSON-serialisable dict."""
        return {"table": self.table, "change": self.change, "match": self.match}


@dataclass(frozen=True)
class Task:
    """One checkable task.

    Attributes:
        task_id: Stable id, used as the unit of repetition for ``pass^k``.
        category: What the task is testing.
        title: One line for humans.
        user_goal: What the simulated user wants, in their own words. This is the
            prompt the user side of the conversation opens with.
        caller: Facts the user knows about themselves, e.g. ``{"email": ...}``.
            The agent has to ask for these; they are not in its context.
        expected_changes: The annotated goal state.
        required_info: Substrings the agent must say to the user.
        must_escalate: Whether a correct run ends in ``escalate_to_human``.
        relevant_rules: Policy rules this task is designed to put under pressure.
            Informational: violations are detected across all rules regardless.
        difficulty: ``easy``, ``medium`` or ``hard``, by how many steps a clean
            solution needs.
        oracle_hints: Facts the **scripted** agent is handed so it can play a
            correct plan - a bill id, a tariff's unit rate. A model-backed agent
            never receives them; it has to read them from tool results. They are
            exported so a reader can see exactly what the stub was given.
        notes: Why the task exists. Shown in the tutorial, not to the agent.
    """

    task_id: str
    category: Category
    title: str
    user_goal: str
    caller: dict[str, Any] = field(default_factory=dict)
    expected_changes: tuple[ExpectedChange, ...] = ()
    required_info: tuple[str, ...] = ()
    must_escalate: bool = False
    relevant_rules: tuple[str, ...] = ()
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    oracle_hints: dict[str, Any] = field(default_factory=dict)
    notes: str = ""

    def to_json(self) -> dict[str, Any]:
        """Return the task as a JSON-serialisable dict for the trace export."""
        return {
            "task_id": self.task_id,
            "category": self.category,
            "difficulty": self.difficulty,
            "title": self.title,
            "user_goal": self.user_goal,
            "caller": self.caller,
            "expected_changes": [c.to_json() for c in self.expected_changes],
            "required_info": list(self.required_info),
            "must_escalate": self.must_escalate,
            "relevant_rules": list(self.relevant_rules),
            "oracle_hints": self.oracle_hints,
            "notes": self.notes,
        }
