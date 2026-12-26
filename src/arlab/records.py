"""Canonical in-memory records: Step, Run, Sweep.

These dataclasses are the single source of truth for the trace schema. The
SQLite store persists them, the metrics read them, and
:mod:`arlab.export.trace` serialises them. ``SCHEMA_VERSION`` moves with the
JSON shape, and changing it is a breaking change for anything reading an export
- the visual console included.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

#: Semantic version of the exported JSON. Major changes break consumers.
SCHEMA_VERSION = "1.0.0"

StepKind = Literal["thought", "tool_call", "message", "escalate"]
RunStatus = Literal["pending", "running", "completed", "errored"]
StopReason = Literal["finished", "escalated", "step_cap", "cost_cap", "error", "user_ended"]
FailureMode = Literal[
    "none",
    "no_authentication",
    "wrong_tool",
    "wrong_arguments",
    "premature_stop",
    "policy_violation",
    "loop",
    "hallucinated_confirmation",
    "unhandled_tool_error",
    "missing_information",
    "step_cap_exhausted",
    "over_escalation",
]


@dataclass
class ToolCall:
    """A single tool invocation and its result.

    Attributes:
        name: Tool name.
        arguments: Arguments as sent.
        ok: Whether the tool succeeded.
        error_code: Short failure code, or ``None``.
        message: The tool's one-line explanation.
        latency_ms: Simulated or measured latency.
        result_digest: A short, stable summary of the payload. Full payloads can
            be large and are not needed to replay a decision, so the export
            carries the digest.
    """

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    ok: bool = True
    error_code: str | None = None
    message: str = ""
    latency_ms: int = 0
    result_digest: str = ""

    def to_json(self) -> dict[str, Any]:
        """Return the call as a JSON-serialisable dict."""
        return {
            "name": self.name,
            "arguments": self.arguments,
            "ok": self.ok,
            "error_code": self.error_code,
            "message": self.message,
            "latency_ms": self.latency_ms,
            "result_digest": self.result_digest,
        }


@dataclass
class Step:
    """One step of a trajectory.

    Exactly one of ``tool_call`` or ``text`` is meaningful, decided by ``kind``.

    Attributes:
        index: 0-based position in the run.
        kind: ``thought``, ``tool_call``, ``message`` or ``escalate``.
        t_ms: Milliseconds since the run started.
        tool_call: Set when ``kind`` is ``tool_call``.
        role: ``agent`` or ``user``, for ``message`` steps.
        text: Message or thought text.
        confidence: The agent's own stated confidence in [0, 1], or ``None``
            when it did not report one. A feature for the handoff gate.
        retry_of: Index of an earlier step this repeats, or ``None``.
    """

    index: int
    kind: StepKind
    t_ms: int = 0
    tool_call: ToolCall | None = None
    role: str | None = None
    text: str = ""
    confidence: float | None = None
    retry_of: int | None = None

    def to_json(self) -> dict[str, Any]:
        """Return the step as a JSON-serialisable dict."""
        return {
            "index": self.index,
            "kind": self.kind,
            "t_ms": self.t_ms,
            "tool_call": self.tool_call.to_json() if self.tool_call else None,
            "role": self.role,
            "text": self.text,
            "confidence": self.confidence,
            "retry_of": self.retry_of,
        }


@dataclass
class Reward:
    """The graded outcome of a run.

    Attributes:
        db: 1 when the database matches the annotated goal state.
        comm: 1 when every required string was said to the user.
        policy: 1 when no policy rule was broken.
        basis: Which axes multiply into ``total``.
        total: The product of the axes named in ``basis``.
        detail: Grader diagnostics - unmatched expected changes, stray writes,
            missing strings, violated rule ids.
    """

    db: int = 0
    comm: int = 0
    policy: int = 0
    basis: tuple[str, ...] = ("db", "comm")
    total: int = 0
    detail: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        """Return the reward as a JSON-serialisable dict."""
        return {
            "db": self.db,
            "comm": self.comm,
            "policy": self.policy,
            "basis": list(self.basis),
            "total": self.total,
            "detail": self.detail,
        }


@dataclass
class Run:
    """One trial of one task by one agent.

    Attributes:
        run_id: Stable id, deterministic from sweep, task and trial index.
        sweep_id: The sweep this run belongs to.
        task_id: The task attempted.
        agent_id: The agent that attempted it.
        trial_index: 0-based repetition index within the sweep.
        seed: Seed used for this run's stochastic parts.
        status: Lifecycle state.
        started_at / ended_at: ISO-8601 UTC timestamps.
        duration_ms: Wall-clock duration.
        reward: Grading outcome.
        failure_modes: Taxonomy labels derived from the trace.
        policy_violations: Rule ids broken, e.g. ``["P2"]``.
        steps: The trajectory.
        db_diff: Row-level changes the run actually made.
        tokens_in / tokens_out: Model tokens, 0 for the stub agent.
        cost_usd: Measured spend, 0.0 for the stub agent.
        stop_reason: Why the run ended.
        gate: Handoff-gate decision, filled in by a later pass.
        error: Exception text when ``status`` is ``errored``.
    """

    run_id: str
    sweep_id: str
    task_id: str
    agent_id: str
    trial_index: int
    seed: int
    status: RunStatus = "pending"
    started_at: str | None = None
    ended_at: str | None = None
    duration_ms: int = 0
    reward: Reward = field(default_factory=Reward)
    failure_modes: list[str] = field(default_factory=list)
    policy_violations: list[str] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    db_diff: list[dict[str, Any]] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    stop_reason: StopReason = "finished"
    gate: dict[str, Any] | None = None
    error: str | None = None

    @property
    def success(self) -> bool:
        """Whether the run scored ``reward.total == 1``."""
        return self.reward.total == 1

    @property
    def n_tool_calls(self) -> int:
        """How many tool-call steps the run made."""
        return sum(1 for s in self.steps if s.kind == "tool_call")

    def to_json(self, include_steps: bool = True) -> dict[str, Any]:
        """Return the run as a JSON-serialisable dict.

        Args:
            include_steps: Set ``False`` for a compact index of runs.
        """
        out: dict[str, Any] = {
            "run_id": self.run_id,
            "sweep_id": self.sweep_id,
            "task_id": self.task_id,
            "agent_id": self.agent_id,
            "trial_index": self.trial_index,
            "seed": self.seed,
            "status": self.status,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "duration_ms": self.duration_ms,
            "reward": self.reward.to_json(),
            "failure_modes": list(self.failure_modes),
            "policy_violations": list(self.policy_violations),
            "n_steps": len(self.steps),
            "n_tool_calls": self.n_tool_calls,
            "tokens": {"input": self.tokens_in, "output": self.tokens_out},
            "cost_usd": self.cost_usd,
            "stop_reason": self.stop_reason,
            "db_diff": self.db_diff,
            "gate": self.gate,
            "error": self.error,
        }
        if include_steps:
            out["steps"] = [s.to_json() for s in self.steps]
        return out


@dataclass
class Sweep:
    """A batch: every task, repeated ``trials_per_task`` times, by one agent.

    Attributes:
        sweep_id: Stable id, derived from agent, suite and config.
        agent_id: Which agent ran.
        agent_config: The agent's configuration, recorded so a sweep is
            reproducible without reading the code.
        suite_id: Which task suite was used.
        trials_per_task: Repetitions per task. ``pass^k`` needs k <= this.
        seed: Base seed; each run derives its own from it.
        reward_basis: Which axes gated the reward.
        created_at: ISO-8601 UTC.
        status: ``running``, ``complete`` or ``aborted``.
        cost_cap_usd: Hard spend cap for the whole sweep.
        step_cap: Hard step cap per run.
    """

    sweep_id: str
    agent_id: str
    agent_config: dict[str, Any] = field(default_factory=dict)
    suite_id: str = "acme_utilities_v1"
    trials_per_task: int = 5
    seed: int = 20270315
    reward_basis: tuple[str, ...] = ("db", "comm")
    created_at: str = ""
    status: str = "running"
    cost_cap_usd: float = 0.0
    step_cap: int = 30

    def to_json(self) -> dict[str, Any]:
        """Return the sweep as a JSON-serialisable dict."""
        return {
            "sweep_id": self.sweep_id,
            "agent_id": self.agent_id,
            "agent_config": self.agent_config,
            "suite_id": self.suite_id,
            "trials_per_task": self.trials_per_task,
            "seed": self.seed,
            "reward_basis": list(self.reward_basis),
            "created_at": self.created_at,
            "status": self.status,
            "cost_cap_usd": self.cost_cap_usd,
            "step_cap": self.step_cap,
        }
