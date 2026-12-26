"""The agent interface.

The **harness owns the loop**, not the agent. An agent is asked for one action
at a time and the harness applies it, records it, counts it against the step cap
and the cost cap, and decides whether the run is over.

That split is what lets a scripted stub and a model-backed agent sit behind the
same interface, and it is what makes a sweep resumable: the harness knows where
it is, the agent does not have to.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar, Literal

from arlab.domain.tools import ToolResult, ToolSpec
from arlab.records import Step
from arlab.tasks.schema import Task

ActionKind = Literal["tool_call", "say", "think", "finish"]


@dataclass
class Action:
    """One thing an agent wants to do next.

    Attributes:
        kind: ``tool_call``, ``say``, ``think`` or ``finish``.
        tool: Tool name when ``kind`` is ``tool_call``.
        arguments: Tool arguments.
        text: What to say or think.
        confidence: The agent's own confidence in [0, 1], or ``None``. Recorded
            as a feature for the handoff gate, never used to grade.
    """

    kind: ActionKind
    tool: str | None = None
    arguments: dict[str, Any] = field(default_factory=dict)
    text: str = ""
    confidence: float | None = None


@dataclass
class RunContext:
    """Everything the agent may see when choosing its next action.

    Attributes:
        task: The task being attempted. An agent sees ``user_goal`` through the
            user's messages, never ``expected_changes``.
        policy: The text of ``policy.md``.
        tools: The tool contracts.
        steps: The trajectory so far.
        last_result: The most recent tool result, or ``None``.
        step_budget_left: Steps remaining before the cap.
    """

    task: Task
    policy: str
    tools: dict[str, ToolSpec]
    steps: list[Step]
    last_result: ToolResult | None = None
    step_budget_left: int = 30

    def tool_calls(self, name: str | None = None) -> list[Step]:
        """Return tool-call steps so far, optionally filtered by tool name."""
        return [
            s
            for s in self.steps
            if s.kind == "tool_call"
            and s.tool_call is not None
            and (name is None or s.tool_call.name == name)
        ]

    def last_user_message(self) -> str:
        """Return the most recent thing the user said, or an empty string."""
        for step in reversed(self.steps):
            if step.kind == "message" and step.role == "user":
                return step.text
        return ""

    def succeeded(self, name: str) -> Step | None:
        """Return the first successful call to ``name``, or ``None``."""
        for step in self.tool_calls(name):
            if step.tool_call is not None and step.tool_call.ok:
                return step
        return None


class Agent(ABC):
    """Base class for anything the harness can run.

    Attributes:
        agent_id: Stable identifier, used in run ids and metrics.
        config: Configuration, recorded in the sweep so a result is reproducible
            without reading the code.
    """

    agent_id: str = "agent"
    config: ClassVar[dict[str, Any]] = {}

    #: Cost of the last action, in US dollars. The stub leaves this at zero; a
    #: model-backed agent sets it per call so the harness can enforce its cap.
    last_cost_usd: float = 0.0
    #: Tokens used by the last action, for the same reason.
    last_tokens_in: int = 0
    last_tokens_out: int = 0

    @abstractmethod
    def act(self, ctx: RunContext) -> Action:
        """Return the next action given the trajectory so far."""

    def reset(self, seed: int) -> None:
        """Prepare for a fresh run with the given seed. Override if stateful."""
        return None
