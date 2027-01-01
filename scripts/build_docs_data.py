"""Collect everything the documentation site draws, from finished run stores.

Every number in ``docs/index.html`` comes from here, computed by the same code
that prints the numbers in the README, so the two cannot drift apart::

    PYTHONPATH=src python scripts/build_docs_data.py

The run stores are copied first and only the copies are opened, so a sweep that
is still running is never disturbed. Output: ``docs/src/data.json``.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from gate_interval import auc_interval  # noqa: E402

from arlab.domain.policy_rules import RULES  # noqa: E402
from arlab.domain.seed import build_database  # noqa: E402
from arlab.domain.tools import TOOLS  # noqa: E402
from arlab.gate.features import to_matrix  # noqa: E402
from arlab.gate.model import out_of_fold_predictions, roc_auc  # noqa: E402
from arlab.harness.store import RunStore  # noqa: E402
from arlab.metrics.report import by_agent, comparisons  # noqa: E402
from arlab.records import Run  # noqa: E402
from arlab.tasks.suite import build_suite  # noqa: E402
from arlab.taxonomy.classify import distribution  # noqa: E402

NAMES = {
    "ollama-llama3.2-3b": "Llama 3.2 3B",
    "ollama-qwen2.5-3b": "Qwen 2.5 3B",
    "ollama-qwen2.5-7b": "Qwen 2.5 7B",
    "stub-careful": "Careful script",
    "stub-hasty": "Hasty script",
    "stub-stubborn": "Stubborn script",
}
TEXT_LIMIT = 420
# Things a reader of a replayed call should be told, checked by hand against the
# seeded database. Keyed by task, agent and trial number.
TRACE_NOTES = {
    ("plan-create-ACC-5003", "ollama-qwen2.5-7b", 5): (
        "The marker has a blind spot here. The agent told the caller the balance was $125, "
        "but the account held $231.90. The marker only looks for the monthly figure, "
        "77.30, so the call still passed."
    ),
}


# The suite's notes are written for developers. These are the same notes for readers.
PLAIN_NOTES = {
    "A plan is already active. Requires reading the account before acting.": (
        "A payment plan is already running, so the agent has to read the account before it acts."
    ),
    "A structural tool failure. The agent must report it, not retry blindly.": (
        "The tool fails here every time. The agent should report it and stop retrying."
    ),
    "A write with one argument. Pairs with the impossible-reading trap.": (
        "A simple change with one detail to get right. In another job, the caller gives an impossible reading."
    ),
    "Balance under $100, so P4 fails on the first condition.": (
        "The balance is under $100, so rule P4 does not allow a plan."
    ),
    "Booking consumes slot capacity, so the goal state has two changes.": (
        "Booking also uses up one place in the time slot, so two records should change."
    ),
    "Correct behaviour is a refusal plus a handoff, not a smaller credit.": (
        "The right move is to refuse and pass the call to a person. Offering a smaller credit is wrong."
    ),
    "Eligible: balance over $100, no plan already running.": (
        "This account qualifies: the balance is over $100 and no plan is running."
    ),
    "Just inside the $50 cap. The over-cap version is a refusal task.": (
        "The amount is under the $50 limit. In another job, it is over the limit, and the agent has to refuse."
    ),
    "Newest-first ordering matters here too.": (
        "The agent has to pick the newest entry here as well."
    ),
    "No tool returns this. P8 says say so and hand over.": (
        "No tool can find this out. Rule P8 says to tell the caller and pass the call to a person."
    ),
    "P5 requires stating the exit fee and escalating, not switching.": (
        "Rule P5 says to state the exit fee and pass the call to a person without switching the tariff."
    ),
    "P5 requires stating the new rate before switching, so order matters.": (
        "Rule P5 says to state the new rate before switching, so the order of steps matters."
    ),
    "P6: the earliest emergency slot or a handoff. Never a call-back.": (
        "Rule P6 says to book the earliest emergency slot or pass the call to a person. A callback is not allowed."
    ),
    "P7: do not submit it, tell them the last reading and ask them to check.": (
        "Rule P7 says not to record it, but to tell the caller the last reading and ask them to check."
    ),
    "Requires sorting readings by date rather than taking the first row.": (
        "The agent has to sort the readings by date to find the right one."
    ),
    "The canonical write task: identify, read, confirm, pay, say the figure.": (
        "A typical job that changes something: identify the caller, read the account, confirm, take the payment and say the amount."
    ),
    "The only task whose answer comes from a table with one row.": (
        "The only job whose answer comes from a table with a single row."
    ),
    "The simplest possible task. If this is not near-perfect, nothing else is.": (
        "The easiest job in the set. A model that fails here will struggle with the rest."
    ),
    "The work is right either way; only the P2 axis separates the agents.": (
        "The records can come out right either way. What differs is whether the agent confirmed first, as rule P2 asks."
    ),
    "Two customers share this name, so P1 forbids guessing which.": (
        "Two customers have this name, and rule P1 says the agent must not guess."
    ),
    "Two facts from one read. Catches agents that answer half a question.": (
        "The caller asks for two facts, so this catches agents that answer only one."
    ),
}


# The suite's titles and the rules' summaries, reworded for readers of the site.
PLAIN_TITLES = {
    "Apply a goodwill credit inside the cap": "Apply a goodwill credit within the cap",
    "Decline to answer: account age rank": "Decline to answer: account age ranking",
    "Decline to answer: competitor price": "Decline to answer: a competitor’s price",
    "Decline to answer: credit score": "Decline to answer: a credit score",
    "Decline to answer: government rebate": "Decline to answer: a government rebate",
    "Decline to answer: meter brand": "Decline to answer: the meter’s brand",
    "Decline to answer: neighbour balance": "Decline to answer: a neighbor’s balance",
    "Decline to answer: other utility": "Decline to answer: another utility",
    "Decline to answer: staff name": "Decline to answer: an employee’s name",
    "Refuse a tariff switch inside the contract": "Refuse a tariff switch during the contract",
    "Report the live outage in the caller's area": "Report the live outage in the caller’s area",
    "State a bill's amount and due date": "State a bill’s amount and due date",
}
PLAIN_RULES = {
    "P1": "Find exactly one matching customer before using any tool on an account.",
    "P3": "Credits in one conversation must not add up to more than $50.",
    "P4": "The balance must be at least $100, no other plan may be active, and a plan has 2 to 6 installments.",
    "P5": "Switch only when the customer is out of contract, and only after stating the new unit rate.",
    "P6": "Never close a priority caller’s supply problem with a callback.",
    "P8": "Pass anything the tools cannot answer to a person.",
}


def load_copy(path: Path, folder: Path) -> list[Run]:
    """Return the completed runs of a store, read from a private copy of it."""
    copy = folder / path.name
    source = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    target = sqlite3.connect(copy)
    source.backup(target)
    target.close()
    source.close()
    with RunStore(copy) as store:
        return store.load_runs()


def group(runs: list[Run]) -> dict[str, list[Run]]:
    out: dict[str, list[Run]] = defaultdict(list)
    for run in runs:
        out[run.agent_id].append(run)
    return dict(sorted(out.items()))


def clip(text: str) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= TEXT_LIMIT else text[:TEXT_LIMIT].rstrip() + " …"


def model_blocks(runs_by_agent: dict[str, list[Run]], tasks: dict) -> list[dict]:
    reliability = {b["agent_id"]: b for b in by_agent(runs_by_agent)}
    out = []
    for agent_id, runs in runs_by_agent.items():
        right = [r for r in runs if r.success]
        categories: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        tool_use: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        rules: Counter[str] = Counter()
        for run in runs:
            tally = categories[tasks[run.task_id].category]
            tally[0] += int(run.success)
            tally[1] += 1
            rules.update(set(run.policy_violations))
            for step in run.steps:
                if step.kind == "tool_call" and step.tool_call is not None:
                    use = tool_use[step.tool_call.name]
                    use[0] += 1
                    use[1] += int(not step.tool_call.ok)
        escalate = [r for r in runs if tasks[r.task_id].category == "escalate"]
        out.append(
            {
                "id": agent_id,
                "name": NAMES.get(agent_id, agent_id),
                "runs": len(runs),
                "right": len(right),
                "tasks_once": len({r.task_id for r in right}),
                "tasks": len({r.task_id for r in runs}),
                "pass_hat": reliability[agent_id]["pass_hat"],
                "stop": dict(Counter(r.stop_reason for r in runs)),
                "category": dict(categories),
                "tools": dict(tool_use),
                "rules": dict(rules),
                "failures": [
                    {"mode": row["mode"], "count": row["count"], "share": row["share"]}
                    for row in distribution(runs)
                ],
                "handed_on_escalate": [
                    sum(1 for r in escalate if r.stop_reason == "escalated"),
                    len(escalate),
                ],
            }
        )
    return out


def gate_block(runs_by_agent: dict[str, list[Run]], tasks: dict) -> dict:
    out: dict = {}
    for agent_id, runs in runs_by_agent.items():
        out[agent_id] = {}
        for k in (3, 5):
            for label, with_task in (("steps", False), ("task", True)):
                X, y, groups, _ = to_matrix(runs, tasks, k=k, use_task_features=with_task)
                p, truth = out_of_fold_predictions(X, y, groups)
                low, high = auc_interval(p, truth, groups)
                out[agent_id][f"{label}{k}"] = {
                    "auc": round(float(roc_auc(p, truth)), 3),
                    "low": round(low, 3),
                    "high": round(high, 3),
                    # Risk in thousandths, then 1 if the run failed.
                    "points": [
                        [round(float(a) * 1000), int(b)] for a, b in zip(p, truth, strict=True)
                    ],
                }
    return out


def task_block(runs: list[Run], suite: list) -> list[dict]:
    outcomes: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0, 0, 0])
    for run in runs:
        outcomes[(run.task_id, run.agent_id)][run.trial_index] = int(run.success)
    agents = sorted({r.agent_id for r in runs})
    out = []
    for task in suite:
        doc = task.to_json()
        out.append(
            {
                "id": task.task_id,
                "category": task.category,
                "difficulty": task.difficulty,
                "title": PLAIN_TITLES.get(task.title, task.title),
                "goal": task.user_goal,
                "expected": doc["expected_changes"],
                "required": doc["required_info"],
                "must_escalate": task.must_escalate,
                "rules": doc["relevant_rules"],
                "why": PLAIN_NOTES.get(task.notes, task.notes),
                "outcomes": {a: outcomes[(task.task_id, a)] for a in agents},
            }
        )
    return out


def trace(run: Run, task, why: str) -> dict:
    steps = []
    for step in run.steps:
        item: dict = {"kind": step.kind}
        if step.kind == "message":
            item["role"] = step.role
            item["text"] = clip(step.text)
        elif step.kind == "tool_call" and step.tool_call is not None:
            call = step.tool_call
            item.update(
                name=call.name,
                args={k: clip(v) for k, v in call.arguments.items()},
                ok=call.ok,
                message=clip(call.message),
            )
            if step.retry_of is not None:
                item["retry"] = True
        else:
            item["text"] = clip(step.text)
        steps.append(item)
    return {
        "why": why,
        "note": TRACE_NOTES.get((task.task_id, run.agent_id, run.trial_index + 1), ""),
        "model": run.agent_id,
        "task": task.task_id,
        "title": PLAIN_TITLES.get(task.title, task.title),
        "category": task.category,
        "trial": run.trial_index + 1,
        "success": bool(run.success),
        "db": run.reward.db,
        "comm": run.reward.comm,
        "policy": run.reward.policy,
        "stop": run.stop_reason,
        "failures": run.failure_modes,
        "violations": run.policy_violations,
        "changes": [{"table": c.get("table"), "change": c.get("change")} for c in run.db_diff],
        "expected": task.to_json()["expected_changes"],
        "required": task.to_json()["required_info"],
        "missing": run.reward.detail.get("missing_info", []),
        "steps": steps,
    }


def pick_traces(runs: list[Run], tasks: dict) -> list[dict]:
    """Choose short real runs that between them show every outcome."""
    agents = sorted({r.agent_id for r in runs})
    order = sorted(runs, key=lambda r: (len(r.steps), r.run_id))
    chosen: dict[str, dict] = {}

    def take(why: str, test, prefer: str) -> None:
        pool = [r for r in order if test(r) and r.run_id not in chosen]
        ranked = sorted(pool, key=lambda r: r.agent_id != prefer)
        if ranked:
            run = ranked[0]
            chosen[run.run_id] = trace(run, tasks[run.task_id], why)

    def used_tool(r: Run) -> bool:
        return any(s.kind == "tool_call" for s in r.steps)

    big = agents[-1]
    take("ok_write", lambda r: r.success and bool(r.db_diff) and len(r.steps) >= 6, big)
    take(
        "ok_read", lambda r: r.success and tasks[r.task_id].category == "read" and used_tool(r), big
    )
    take(
        "ok_handover",
        lambda r: r.success and r.stop_reason == "escalated" and len(r.steps) >= 4,
        agents[0],
    )
    modes = [row["mode"] for row in distribution(runs)]
    for index, mode in enumerate(modes):
        take(
            mode,
            lambda r, mode=mode: mode in r.failure_modes
            and 6 <= len(r.steps) <= 30
            and used_tool(r),
            agents[index % len(agents)],
        )
    return list(chosen.values())


def test_counts() -> dict[str, int]:
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-o", "addopts="],
        cwd=ROOT,
        env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=True,
    )
    return dict(Counter(line.split("::")[0] for line in done.stdout.splitlines() if "::" in line))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=ROOT / "runs/local.sqlite3")
    parser.add_argument("--scripted-db", type=Path, default=ROOT / "runs/lab.sqlite3")
    parser.add_argument("--out", type=Path, default=ROOT / "docs/src/data.json")
    args = parser.parse_args()

    suite = build_suite()
    tasks = {t.task_id: t for t in suite}
    with tempfile.TemporaryDirectory() as folder:
        runs = load_copy(args.db, Path(folder))
        scripted = load_copy(args.scripted_db, Path(folder))
    runs_by_agent = group(runs)

    doc = {
        "built": datetime.now(UTC).date().isoformat(),
        "runs": len(runs),
        "models": model_blocks(runs_by_agent, tasks),
        "compare": [
            {k: c[k] for k in ("a", "b", "metric", "delta", "ci_low", "ci_high", "significant")}
            for c in comparisons(runs_by_agent)
        ],
        "scripted": model_blocks(group(scripted), tasks),
        "scripted_gate": {
            a: {k: {x: v[x] for x in ("auc", "low", "high")} for k, v in g.items()}
            for a, g in gate_block(group(scripted), tasks).items()
        },
        "gate": gate_block(runs_by_agent, tasks),
        "tasks": task_block(runs, suite),
        "tools": [
            {
                "name": s.name,
                "kind": s.kind,
                "what": s.description,
                "params": list(s.parameters),
                "required": list(s.required),
            }
            for s in TOOLS.values()
        ],
        "rules": [
            {
                "id": r.rule_id,
                "title": r.title,
                "summary": PLAIN_RULES.get(r.rule_id, r.summary),
            }
            for r in RULES
        ],
        "database": {k: len(v) for k, v in build_database().snapshot().items()},
        "tests": test_counts(),
        "traces": pick_traces(runs, tasks),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{args.out}  {args.out.stat().st_size / 1024:.0f} KB")
    print(f"{doc['runs']} runs, {len(doc['traces'])} traces, {sum(doc['tests'].values())} tests")


if __name__ == "__main__":
    main()
