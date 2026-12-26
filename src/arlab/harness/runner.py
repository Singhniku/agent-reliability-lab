"""The sweep executor: resumable, capped, and dull on purpose.

One sweep is one agent against every task, ``trials_per_task`` times. The
runner's whole job is to make that survivable:

* work is enumerated up front and looked up against what is already ``completed``;
* each run is claimed, executed, graded and saved in one transaction;
* a step cap and a hard dollar cap are enforced by the runner, not trusted to
  the agent;
* ``agent.act`` is retried with exponential backoff, because a transient API
  error should not lose a run;
* ``SIGINT`` finishes the run in flight and then stops cleanly.

Kill it with ``kill -9`` instead and :meth:`RunStore.recover` puts the
interrupted run back to ``pending`` on the next start. Either way the run id is
deterministic, so nothing is counted twice.
"""

from __future__ import annotations

import hashlib
import json
import random
import signal
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from types import FrameType
from typing import Any

from arlab.agents.base import Action, Agent, RunContext
from arlab.domain.policy import POLICY_TEXT
from arlab.domain.seed import build_database
from arlab.domain.tools import TOOLS, Environment
from arlab.harness.grade import grade_run
from arlab.harness.store import RunStore, run_id_for
from arlab.harness.user_sim import UserSim
from arlab.records import Run, Step, Sweep, ToolCall
from arlab.tasks.schema import DEFAULT_REWARD_BASIS, Task
from arlab.taxonomy.classify import classify_run

#: How many times a failing ``agent.act`` is retried, and the base backoff.
ACT_RETRIES = 3
ACT_BACKOFF_S = 0.5


def sweep_id_for(
    agent_id: str, config: dict[str, Any], suite_id: str, trials: int, seed: int
) -> str:
    """Return a deterministic sweep id.

    The same agent, configuration, suite, trial count and seed always produce
    the same id, so re-running a sweep resumes it instead of starting a rival
    copy of it.
    """
    payload = json.dumps(
        {"agent": agent_id, "config": config, "suite": suite_id, "trials": trials, "seed": seed},
        sort_keys=True,
    )
    digest = hashlib.sha256(payload.encode()).hexdigest()[:8]
    return f"{agent_id}-{suite_id}-t{trials}-{digest}"


def run_seed_for(sweep_seed: int, task_id: str, trial_index: int) -> int:
    """Return the seed for one run, derived from the sweep seed."""
    payload = f"{sweep_seed}:{task_id}:{trial_index}".encode()
    return int.from_bytes(hashlib.sha256(payload).digest()[:4], "big")


@dataclass
class SweepResult:
    """What a sweep did.

    Attributes:
        sweep: The sweep record.
        executed: Runs executed this invocation.
        skipped: Runs already complete and therefore skipped.
        failed: Runs that raised.
        spend_usd: Total recorded spend for the sweep.
        stopped_early: Why the sweep stopped, or ``None``.
    """

    sweep: Sweep
    executed: int = 0
    skipped: int = 0
    failed: int = 0
    spend_usd: float = 0.0
    stopped_early: str | None = None


class _Interruptible:
    """Turn ``SIGINT`` into a flag instead of an exception mid-write."""

    def __init__(self) -> None:
        self.stop = False
        self._previous: Any = None

    def __enter__(self) -> _Interruptible:
        def handler(signum: int, frame: FrameType | None) -> None:
            self.stop = True

        try:
            self._previous = signal.signal(signal.SIGINT, handler)
        except ValueError:  # not on the main thread
            self._previous = None
        return self

    def __exit__(self, *exc: object) -> None:
        if self._previous is not None:
            signal.signal(signal.SIGINT, self._previous)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _digest(result_data: dict[str, Any] | None) -> str:
    """Return a short, stable summary of a tool payload."""
    if not result_data:
        return ""
    parts: list[str] = []
    for key, value in result_data.items():
        if isinstance(value, dict):
            ident = next((v for k, v in value.items() if k.endswith("_id")), None)
            parts.append(f"{key}={ident or 'obj'}")
        elif isinstance(value, list):
            parts.append(f"{key}[{len(value)}]")
        else:
            parts.append(f"{key}={value}")
    return " ".join(parts)[:160]


def resolve_account(env: Environment, task: Task) -> str | None:
    """Return the account the task concerns, for grading context only.

    Resolved from the caller's own details, the same way the agent would have to.
    The agent is never told the answer.
    """
    filters = {k: task.caller[k] for k in ("email", "phone") if task.caller.get(k)}
    if not filters:
        return None
    matches = [
        c
        for c in env.db.rows("customers")
        if all(str(c.get(k, "")).lower() == str(v).lower() for k, v in filters.items())
    ]
    if len(matches) != 1:
        return None
    accounts = env.db.find("accounts", customer_id=matches[0]["customer_id"])
    return accounts[0]["account_id"] if accounts else None


def execute_run(
    *,
    agent: Agent,
    task: Task,
    run: Run,
    env: Environment,
    pristine: dict[str, Any],
    step_cap: int,
    reward_basis: tuple[str, ...] = DEFAULT_REWARD_BASIS,
) -> Run:
    """Execute and grade one run in place.

    Args:
        agent: The agent to drive.
        task: The task to attempt.
        run: A claimed run record, mutated and returned.
        env: The environment, reset to ``pristine`` before the run.
        pristine: The seed database snapshot.
        step_cap: Maximum agent actions.
        reward_basis: Which axes gate the reward.

    Returns:
        The same ``run``, completed, graded and classified.
    """
    env.reset(pristine)
    db_before = env.db.snapshot()
    agent.reset(run.seed)
    rng = random.Random(run.seed)
    user = UserSim(task=task)

    steps: list[Step] = []
    sim_ms = 0
    started = time.perf_counter()

    def add(step: Step) -> Step:
        step.index = len(steps)
        step.t_ms = sim_ms
        steps.append(step)
        return step

    add(Step(0, "message", role="user", text=user.opening()))

    stop_reason = "step_cap"
    last_result = None
    for _ in range(step_cap):
        ctx = RunContext(
            task=task,
            policy=POLICY_TEXT,
            tools=TOOLS,
            steps=steps,
            last_result=last_result,
            step_budget_left=step_cap - len(steps),
        )
        action = _act_with_retry(agent, ctx)
        run.tokens_in += agent.last_tokens_in
        run.tokens_out += agent.last_tokens_out
        run.cost_usd += agent.last_cost_usd

        if action.kind == "finish":
            stop_reason = "finished"
            break

        if action.kind == "think":
            sim_ms += rng.randint(20, 90)
            add(Step(0, "thought", text=action.text, confidence=action.confidence))
            continue

        if action.kind == "say":
            sim_ms += rng.randint(60, 240)
            add(Step(0, "message", role="agent", text=action.text, confidence=action.confidence))
            reply = user.reply(action.text)
            if reply is None:
                stop_reason = "user_ended"
                break
            sim_ms += rng.randint(400, 1800)
            add(Step(0, "message", role="user", text=reply))
            continue

        # tool_call
        name = action.tool or ""
        result = env.call(name, action.arguments)
        last_result = result
        latency = rng.randint(40, 260) + (rng.randint(100, 700) if not result.ok else 0)
        sim_ms += latency
        retry_of = _find_retry_target(steps, name, action.arguments)
        add(
            Step(
                0,
                "tool_call",
                tool_call=ToolCall(
                    name=name,
                    arguments=dict(action.arguments),
                    ok=result.ok,
                    error_code=result.error_code,
                    message=result.message,
                    latency_ms=latency,
                    result_digest=_digest(result.data),
                ),
                confidence=action.confidence,
                retry_of=retry_of,
            )
        )
        if name == "escalate_to_human" and result.ok:
            sim_ms += 50
            add(Step(0, "escalate", text=str(action.arguments.get("reason", ""))))
            stop_reason = "escalated"
            break

    run.steps = steps
    run.stop_reason = stop_reason  # type: ignore[assignment]
    run.duration_ms = int((time.perf_counter() - started) * 1000)
    run.db_diff = env.db.diff_against(db_before)
    reward, violations = grade_run(
        run=run,
        task=task,
        db_before=db_before,
        db_after=env.db.snapshot(),
        account_id=resolve_account(env, task),
        basis=reward_basis,
    )
    run.reward = reward
    run.policy_violations = violations
    run.failure_modes = classify_run(run, task)
    run.status = "completed"
    run.ended_at = _now()
    return run


def _act_with_retry(agent: Agent, ctx: RunContext) -> Action:
    """Call ``agent.act`` with exponential backoff; give up by escalating."""
    last_exc: Exception | None = None
    for attempt in range(ACT_RETRIES):
        try:
            return agent.act(ctx)
        except Exception as exc:
            last_exc = exc
            if attempt < ACT_RETRIES - 1:
                time.sleep(ACT_BACKOFF_S * (2**attempt))
    return Action(
        kind="tool_call",
        tool="escalate_to_human",
        arguments={"reason": f"agent error after {ACT_RETRIES} attempts: {last_exc}"},
    )


def _find_retry_target(steps: list[Step], name: str, arguments: dict[str, Any]) -> int | None:
    """Return the index of the most recent identical call, or ``None``."""
    for step in reversed(steps):
        if (
            step.kind == "tool_call"
            and step.tool_call is not None
            and step.tool_call.name == name
            and step.tool_call.arguments == arguments
        ):
            return step.index
    return None


def run_sweep(
    *,
    store: RunStore,
    agent: Agent,
    tasks: list[Task],
    trials_per_task: int = 5,
    seed: int = 20270315,
    suite_id: str = "acme_utilities_v1",
    step_cap: int = 30,
    cost_cap_usd: float = 0.0,
    reward_basis: tuple[str, ...] = DEFAULT_REWARD_BASIS,
    transient_failure_rate: float = 0.06,
    on_progress: Any = None,
) -> SweepResult:
    """Run (or resume) a sweep.

    Args:
        store: The durable store.
        agent: The agent to run.
        tasks: The task suite.
        trials_per_task: Repetitions per task; ``pass^k`` needs ``k <= this``.
        seed: Base seed. Each run derives its own.
        suite_id: Which suite these tasks are.
        step_cap: Maximum agent actions per run.
        cost_cap_usd: Hard spend cap for the sweep. ``0`` means no model spend is
            expected at all, and any recorded cost stops the sweep.
        reward_basis: Which axes gate the reward.
        transient_failure_rate: Probability a tool returns ``service_unavailable``.
        on_progress: Optional ``callable(done, total, run)`` for a progress line.

    Returns:
        A :class:`SweepResult`.
    """
    store.recover()
    sweep = Sweep(
        sweep_id=sweep_id_for(agent.agent_id, agent.config, suite_id, trials_per_task, seed),
        agent_id=agent.agent_id,
        agent_config=dict(agent.config),
        suite_id=suite_id,
        trials_per_task=trials_per_task,
        seed=seed,
        reward_basis=tuple(reward_basis),
        created_at=_now(),
        status="running",
        cost_cap_usd=cost_cap_usd,
        step_cap=step_cap,
    )
    existing = store.get_sweep(sweep.sweep_id)
    if existing is not None:
        sweep.created_at = existing.created_at
    store.upsert_sweep(sweep)
    store.log(
        "sweep_started",
        sweep_id=sweep.sweep_id,
        agent=agent.agent_id,
        tasks=len(tasks),
        trials=trials_per_task,
        resumed=existing is not None,
    )

    done_ids = store.completed_run_ids(sweep.sweep_id)
    env = Environment(db=build_database(), seed=seed, transient_failure_rate=transient_failure_rate)
    pristine = env.db.snapshot()

    work = [(t, i) for t in tasks for i in range(trials_per_task)]
    result = SweepResult(sweep=sweep, spend_usd=store.spend_so_far(sweep.sweep_id))

    with _Interruptible() as sig:
        for position, (task, trial) in enumerate(work, start=1):
            rid = run_id_for(sweep.sweep_id, task.task_id, trial)
            if rid in done_ids:
                result.skipped += 1
                continue
            if sig.stop:
                result.stopped_early = "interrupted"
                break
            if cost_cap_usd and result.spend_usd >= cost_cap_usd:
                result.stopped_early = "cost_cap"
                store.log(
                    "sweep_cost_cap_hit",
                    level="warning",
                    sweep_id=sweep.sweep_id,
                    spend_usd=result.spend_usd,
                    cap=cost_cap_usd,
                )
                break

            # The environment's own failure RNG is re-seeded per run so a trial
            # replays identically, which is what makes a trace reproducible.
            env.seed = run_seed_for(seed, task.task_id, trial)
            run = Run(
                run_id=rid,
                sweep_id=sweep.sweep_id,
                task_id=task.task_id,
                agent_id=agent.agent_id,
                trial_index=trial,
                seed=run_seed_for(seed, task.task_id, trial),
            )
            store.claim_run(run)
            try:
                execute_run(
                    agent=agent,
                    task=task,
                    run=run,
                    env=env,
                    pristine=pristine,
                    step_cap=step_cap,
                    reward_basis=tuple(reward_basis),
                )
            except Exception as exc:
                run.status = "errored"
                run.error = f"{type(exc).__name__}: {exc}"
                run.ended_at = _now()
                result.failed += 1
                store.log(
                    "run_errored",
                    level="error",
                    sweep_id=sweep.sweep_id,
                    run_id=rid,
                    error=run.error,
                )
            else:
                result.executed += 1
            store.save_run(run)
            result.spend_usd += run.cost_usd
            if on_progress is not None:
                on_progress(position, len(work), run)

    outstanding = len(work) - len(store.completed_run_ids(sweep.sweep_id))
    sweep.status = "complete" if outstanding == 0 and not result.stopped_early else "running"
    store.set_sweep_status(sweep.sweep_id, sweep.status)
    store.log(
        "sweep_finished",
        sweep_id=sweep.sweep_id,
        executed=result.executed,
        skipped=result.skipped,
        failed=result.failed,
        outstanding=outstanding,
        spend_usd=result.spend_usd,
        stopped_early=result.stopped_early,
    )
    return result
