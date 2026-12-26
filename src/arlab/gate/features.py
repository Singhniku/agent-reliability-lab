"""Features read off the first ``k`` steps of a trajectory.

The gate has to decide *early*, so it may only see what a monitor would have
seen by step ``k``: how many calls have been made, how many came back as
errors, whether the same call is being repeated, whether the customer has been
identified yet, how long it is taking, and what confidence the agent reported.

Two things are deliberately excluded:

* **The outcome, and anything downstream of it.** No reward, no failure label,
  no step after ``k``.
* **The task id.** Keeping it would let the model memorise which tasks are hard
  instead of learning what trouble looks like. ``category`` and ``difficulty``
  are available as an opt-in, because an operator genuinely knows them at
  dispatch time, and the report shows the score with and without them.
"""

from __future__ import annotations

from collections import Counter
from math import log2
from typing import TYPE_CHECKING, Any

from arlab.domain.tools import WRITE_TOOLS
from arlab.tasks.schema import Category

if TYPE_CHECKING:  # pragma: no cover - typing only
    from arlab.records import Run
    from arlab.tasks.schema import Task

#: Feature names, in the order the vectoriser emits them.
TRACE_FEATURES: tuple[str, ...] = (
    "n_steps",
    "n_tool_calls",
    "n_failed_calls",
    "failed_call_rate",
    "n_retries",
    "n_distinct_tools",
    "tool_entropy",
    "n_write_calls",
    "n_agent_messages",
    "authenticated",
    "elapsed_ms",
    "mean_latency_ms",
    "mean_confidence",
    "min_confidence",
    "last_confidence",
    "confidence_drop",
)

#: Task categories, one-hot encoded when task features are enabled.
CATEGORIES: tuple[Category, ...] = ("read", "write", "escalate", "unanswerable", "policy_trap")
DIFFICULTIES: tuple[str, ...] = ("easy", "medium", "hard")

TASK_FEATURES: tuple[str, ...] = (
    *(f"cat_{c}" for c in CATEGORIES),
    *(f"diff_{d}" for d in DIFFICULTIES),
    "n_expected_changes",
    "must_escalate",
)

#: Imputed when an agent reported no confidence at all.
CONFIDENCE_DEFAULT = 0.5


def feature_names(use_task_features: bool = True) -> list[str]:
    """Return the feature names in vector order."""
    return list(TRACE_FEATURES) + (list(TASK_FEATURES) if use_task_features else [])


def extract(
    run: Run, task: Task | None = None, *, k: int = 3, use_task_features: bool = True
) -> dict[str, float]:
    """Return the gate's features for ``run``, seeing only its first ``k`` steps.

    Args:
        run: The run to read. Only ``run.steps[:k]`` is touched.
        task: The task, needed when ``use_task_features`` is set.
        k: How many steps the gate is allowed to see.
        use_task_features: Whether to add task metadata an operator would know.

    Returns:
        Feature name to value.
    """
    steps = run.steps[:k]
    calls = [s for s in steps if s.kind == "tool_call" and s.tool_call is not None]
    failed = [s for s in calls if s.tool_call is not None and not s.tool_call.ok]
    names = [s.tool_call.name for s in calls if s.tool_call is not None]
    counts = Counter(names)
    total = sum(counts.values())
    entropy = -sum((c / total) * log2(c / total) for c in counts.values()) if total else 0.0
    confidences = [s.confidence for s in steps if s.confidence is not None]
    latencies = [s.tool_call.latency_ms for s in calls if s.tool_call is not None]

    out: dict[str, float] = {
        "n_steps": float(len(steps)),
        "n_tool_calls": float(len(calls)),
        "n_failed_calls": float(len(failed)),
        "failed_call_rate": float(len(failed) / len(calls)) if calls else 0.0,
        "n_retries": float(sum(1 for s in steps if s.retry_of is not None)),
        "n_distinct_tools": float(len(counts)),
        "tool_entropy": float(entropy),
        "n_write_calls": float(sum(1 for n in names if n in WRITE_TOOLS)),
        "n_agent_messages": float(
            sum(1 for s in steps if s.kind == "message" and s.role == "agent")
        ),
        "authenticated": float(
            any(
                s.tool_call is not None and s.tool_call.name == "find_customer" and s.tool_call.ok
                for s in calls
            )
        ),
        "elapsed_ms": float(steps[-1].t_ms) if steps else 0.0,
        "mean_latency_ms": float(sum(latencies) / len(latencies)) if latencies else 0.0,
        "mean_confidence": float(sum(confidences) / len(confidences))
        if confidences
        else CONFIDENCE_DEFAULT,
        "min_confidence": float(min(confidences)) if confidences else CONFIDENCE_DEFAULT,
        "last_confidence": float(confidences[-1]) if confidences else CONFIDENCE_DEFAULT,
        "confidence_drop": float(confidences[0] - confidences[-1]) if len(confidences) > 1 else 0.0,
    }

    if use_task_features:
        if task is None:
            raise ValueError("task features requested but no task given")
        for cat in CATEGORIES:
            out[f"cat_{cat}"] = float(task.category == cat)
        for diff in DIFFICULTIES:
            out[f"diff_{diff}"] = float(task.difficulty == diff)
        out["n_expected_changes"] = float(len(task.expected_changes))
        out["must_escalate"] = float(task.must_escalate)
    return out


def to_matrix(
    runs: list[Run],
    tasks: dict[str, Task],
    *,
    k: int = 3,
    use_task_features: bool = True,
) -> tuple[list[list[float]], list[int], list[str], list[str]]:
    """Vectorise ``runs`` for training.

    Returns:
        ``(X, y, groups, names)`` where ``y`` is 1 for a run that went on to
        fail, and ``groups`` is the task id of each row, for grouped
        cross-validation.
    """
    names = feature_names(use_task_features)
    rows: list[list[float]] = []
    labels: list[int] = []
    groups: list[str] = []
    for run in runs:
        if run.status != "completed":
            continue
        feats = extract(run, tasks.get(run.task_id), k=k, use_task_features=use_task_features)
        rows.append([feats[n] for n in names])
        labels.append(0 if run.success else 1)
        groups.append(run.task_id)
    return rows, labels, groups, names


def describe(run: Run, task: Task | None, k: int = 3) -> dict[str, Any]:
    """Return the gate's view of a run, for the trace export."""
    return {"k": k, "features": extract(run, task, k=k, use_task_features=task is not None)}
