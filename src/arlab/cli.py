"""``lab`` - the command line for the Agent Reliability Lab.

Every command is safe to interrupt and safe to repeat. ``lab run`` resumes a
sweep rather than starting a rival copy of it, because the sweep id is derived
from the agent, its configuration, the suite and the seed.

No command contacts a model unless ``--agent`` names a model-backed agent, and
that one refuses to start without an explicit ``--cost-cap``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from arlab.agents.base import Agent
from arlab.agents.llm import available_models, build_ollama_agent
from arlab.agents.stub import PROFILES, build_agent
from arlab.export.sample import build_sample
from arlab.export.trace import DEFAULT_EXPORT_DIR, build_export, write_export
from arlab.gate.model import evaluate_gate, gate_decisions
from arlab.harness.runner import run_sweep
from arlab.harness.store import DEFAULT_DB_PATH, RunStore
from arlab.metrics.passk import pass_hat_curve
from arlab.metrics.report import build_metrics, comparisons
from arlab.records import Run
from arlab.tasks.schema import DEFAULT_REWARD_BASIS, STRICT_REWARD_BASIS
from arlab.tasks.suite import SUITE_ID, build_suite
from arlab.taxonomy.classify import distribution

STUB_NOTE = (
    "Produced by the scripted agent, which deviates from an oracle plan at "
    "configured rates. These numbers describe the pipeline, not any real agent."
)


def _is_stub(agent_id: str) -> bool:
    return agent_id.startswith("stub-")


def _provenance(agent_ids: list[str]) -> tuple[str, str]:
    """Say where a set of runs came from: the export ``source`` and its note.

    A model's results must never be published under the scripted agent's label,
    and the scripted agent's must never pass for a model's.
    """
    models = [a for a in agent_ids if not _is_stub(a)]
    stubs = [a for a in agent_ids if _is_stub(a)]
    if not models:
        return "stub", STUB_NOTE
    note = f"Produced by real language models: {', '.join(models)}."
    if stubs:
        return "mixed", f"{note} Also holds scripted agents, not models: {', '.join(stubs)}."
    return "live", note


def main(argv: list[str] | None = None) -> int:
    """Run the CLI. Returns a process exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "handler", None):
        parser.print_help()
        return 1
    return int(args.handler(args) or 0)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lab", description=__doc__.split("\n")[0])
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"run store path (default: {DEFAULT_DB_PATH})",
    )
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("tasks", help="describe the task suite")
    p.add_argument("--category", help="only this category")
    p.add_argument("--json", action="store_true", help="print the tasks as JSON")
    p.set_defaults(handler=_cmd_tasks)

    p = sub.add_parser("run", help="run or resume a sweep")
    p.add_argument(
        "--agent",
        default="stub-careful",
        help="stub-careful | stub-hasty | stub-stubborn | ollama:<model>",
    )
    p.add_argument("--trials", type=int, default=5, help="trials per task")
    p.add_argument("--limit", type=int, default=0, help="use only the first N tasks")
    p.add_argument("--seed", type=int, default=20270315)
    p.add_argument("--step-cap", type=int, default=30, help="max agent actions per run")
    p.add_argument("--cost-cap", type=float, default=0.0, help="hard spend cap in USD")
    p.add_argument("--failure-rate", type=float, default=0.06, help="transient tool failure rate")
    p.add_argument("--strict", action="store_true", help="fold policy compliance into the reward")
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(handler=_cmd_run)

    p = sub.add_parser("status", help="list sweeps and their progress")
    p.set_defaults(handler=_cmd_status)

    p = sub.add_parser("metrics", help="pass^k curves and paired comparisons")
    p.add_argument("--json", action="store_true")
    p.add_argument("--resamples", type=int, default=10_000)
    p.set_defaults(handler=_cmd_metrics)

    p = sub.add_parser("taxonomy", help="observed failure-mode distribution")
    p.set_defaults(handler=_cmd_taxonomy)

    p = sub.add_parser("gate", help="fit and report the handoff gate")
    p.add_argument("--k", type=int, default=3, help="steps the gate may see")
    p.add_argument("--no-task-features", action="store_true", help="use trajectory features only")
    p.add_argument("--threshold", type=float, default=0.5)
    p.add_argument("--json", action="store_true")
    p.add_argument("--write", action="store_true", help="store each run's decision back on the run")
    p.set_defaults(handler=_cmd_gate)

    p = sub.add_parser("cost", help="project what a model-backed sweep would cost")
    p.add_argument("--agent", default="stub-careful", help="whose trace shapes to project from")
    p.set_defaults(handler=_cmd_cost)

    p = sub.add_parser("export", help="write the JSON trace export")
    p.add_argument("--out", type=Path, default=None)
    p.add_argument("--sample", action="store_true", help="write the synthetic sample instead")
    p.add_argument("--no-steps", action="store_true", help="omit step arrays")
    p.add_argument("--gate-k", type=int, default=3)
    p.set_defaults(handler=_cmd_export)

    return parser


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------


def _cmd_tasks(args: argparse.Namespace) -> int:
    tasks = build_suite()
    if args.category:
        tasks = [t for t in tasks if t.category == args.category]
    if args.json:
        print(json.dumps([t.to_json() for t in tasks], indent=2))
        return 0
    print(f"suite {SUITE_ID}: {len(tasks)} tasks")
    for category, count in Counter(t.category for t in tasks).most_common():
        print(f"  {category:<13} {count:>3}")
    print()
    for difficulty, count in sorted(Counter(t.difficulty for t in tasks).items()):
        print(f"  {difficulty:<13} {count:>3}")
    return 0


def _resolve_agent(name: str) -> Agent | None:
    """Return the agent ``name`` asks for, or ``None`` after printing why not.

    ``stub-<profile>`` builds the scripted agent. ``ollama:<model>`` builds a
    model-backed agent against the local Ollama daemon, which costs nothing but
    needs the daemon running and the model pulled.
    """
    if name.startswith("ollama:"):
        model = name.split(":", 1)[1]
        served = available_models()
        if not served:
            print(
                "no local Ollama daemon answered on 127.0.0.1:11434; start it with 'ollama serve'",
                file=sys.stderr,
            )
            return None
        if model not in served:
            print(
                f"model {model!r} is not pulled; local models: {', '.join(served)}\n"
                f"pull it with: ollama pull {model}",
                file=sys.stderr,
            )
            return None
        return build_ollama_agent(model)

    profile = name.removeprefix("stub-")
    if profile not in PROFILES:
        known = ", ".join("stub-" + p for p in sorted(PROFILES))
        served = available_models()
        extra = "".join("\n  ollama:" + m for m in served)
        print(f"unknown agent {name!r}; known: {known}{extra}", file=sys.stderr)
        return None
    return build_agent(profile)


def _cmd_run(args: argparse.Namespace) -> int:
    agent = _resolve_agent(args.agent)
    if agent is None:
        return 2
    tasks = build_suite()
    if args.limit:
        tasks = tasks[: args.limit]

    def progress(done: int, total: int, run: Run) -> None:
        if args.quiet:
            return
        mark = "." if run.success else ("E" if run.status == "errored" else "x")
        end = "\n" if done % 80 == 0 or done == total else ""
        print(mark, end=end, flush=True)

    with RunStore(args.db) as store:
        result = run_sweep(
            store=store,
            agent=agent,
            tasks=tasks,
            trials_per_task=args.trials,
            seed=args.seed,
            suite_id=SUITE_ID,
            step_cap=args.step_cap,
            cost_cap_usd=args.cost_cap,
            transient_failure_rate=args.failure_rate,
            reward_basis=STRICT_REWARD_BASIS if args.strict else DEFAULT_REWARD_BASIS,
            on_progress=progress,
        )
        if not args.quiet:
            print()
        runs = store.load_runs(result.sweep.sweep_id, with_steps=False)
        passed = sum(1 for r in runs if r.success)
        print(f"sweep    {result.sweep.sweep_id}")
        print(f"executed {result.executed}  skipped {result.skipped}  failed {result.failed}")
        print(f"pass^1   {passed}/{len(runs)} = {passed / max(1, len(runs)):.3f}")
        if result.spend_usd:
            print(f"spend    ${result.spend_usd:.4f}")
        if result.stopped_early:
            print(f"stopped  {result.stopped_early}")
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    with RunStore(args.db) as store:
        sweeps = store.sweeps()
        if not sweeps:
            print("no sweeps yet; try: lab run --agent stub-careful")
            return 0
        for sweep in sweeps:
            runs = store.load_runs(sweep.sweep_id, with_steps=False)
            passed = sum(1 for r in runs if r.success)
            print(f"{sweep.sweep_id}")
            print(
                f"  agent {sweep.agent_id}  status {sweep.status}  "
                f"trials/task {sweep.trials_per_task}"
            )
            print(
                f"  completed {len(runs)}  pass^1 {passed / max(1, len(runs)):.3f}  "
                f"spend ${store.spend_so_far(sweep.sweep_id):.4f}"
            )
    return 0


def _runs_by_agent(store: RunStore, with_steps: bool = True) -> dict[str, list[Run]]:
    grouped: dict[str, list[Run]] = {}
    for sweep in store.sweeps():
        runs = store.load_runs(sweep.sweep_id, with_steps=with_steps)
        if runs:
            grouped.setdefault(sweep.agent_id, []).extend(runs)
    return grouped


def _cmd_metrics(args: argparse.Namespace) -> int:
    with RunStore(args.db) as store:
        grouped = _runs_by_agent(store, with_steps=False)
    if not grouped:
        print("no completed runs; try: lab run", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(build_metrics(grouped, n_resamples=args.resamples), indent=2))
        return 0
    for agent_id, runs in sorted(grouped.items()):
        print(f"\n{agent_id}  ({len(runs)} runs)")
        print(f"  {'k':>2}  {'pass^k':>7}  {'95% CI':>18}")
        for k, est in pass_hat_curve(runs, n_resamples=args.resamples):
            print(f"  {k:>2}  {est.value:>7.3f}  [{est.ci_low:>6.3f}, {est.ci_high:>6.3f}]")
    print("\npaired comparisons (interval over zero means undecided):")
    for row in comparisons(grouped, n_resamples=args.resamples):
        print(f"  {row['sentence']}")
    return 0


def _cmd_taxonomy(args: argparse.Namespace) -> int:
    with RunStore(args.db) as store:
        grouped = _runs_by_agent(store, with_steps=False)
    if not grouped:
        print("no completed runs; try: lab run", file=sys.stderr)
        return 1
    for agent_id, runs in sorted(grouped.items()):
        failing = [r for r in runs if not r.success]
        print(f"\n{agent_id}: {len(failing)} failing of {len(runs)}")
        for row in distribution(runs):
            bar = "#" * int(row["share"] * 40)  # type: ignore[operator]
            print(f"  {row['mode']:<28} {row['count']:>4}  {row['share']:>6.1%} {bar}")
    print("\nA run can carry several labels, so shares sum above 1.")
    return 0


def _cmd_gate(args: argparse.Namespace) -> int:
    tasks = {t.task_id: t for t in build_suite()}
    with RunStore(args.db) as store:
        grouped = _runs_by_agent(store, with_steps=True)
        if not grouped:
            print("no completed runs; try: lab run", file=sys.stderr)
            return 1
        reports = []
        for agent_id, runs in sorted(grouped.items()):
            try:
                report = evaluate_gate(
                    runs,
                    tasks,
                    agent_id=agent_id,
                    k=args.k,
                    use_task_features=not args.no_task_features,
                    note=_provenance([agent_id])[1],
                )
            except ValueError as exc:
                print(f"{agent_id}: {exc}")
                continue
            reports.append(report)
            if args.write:
                decisions = gate_decisions(
                    runs,
                    tasks,
                    k=args.k,
                    threshold=args.threshold,
                    use_task_features=not args.no_task_features,
                )
                for run_id, decision in decisions.items():
                    store.set_gate(run_id, decision)
        if args.json:
            print(json.dumps([r.to_json() for r in reports], indent=2))
            return 0
        for report in reports:
            print(
                f"\n{report.agent_id}  k={report.k}  "
                f"task features {'on' if report.use_task_features else 'off'}"
            )
            print(
                f"  runs {report.n_runs} over {report.n_tasks} tasks, "
                f"failure base rate {report.base_rate:.3f}"
            )
            print(f"  AUC {report.auc:.3f} (chance {report.auc_baseline})")
            print(
                f"  {'thr':>5} {'per attempt':>12} {'kept':>7} {'caught':>7} {'prec':>6} {'F1':>6}"
            )
            for point in report.curve[::2]:
                print(
                    f"  {point.threshold:>5.2f} {point.handoffs_per_run:>12.3f} "
                    f"{point.success_kept:>7.3f} {point.failures_avoided:>7.3f} "
                    f"{point.precision:>6.3f} {point.f1:>6.3f}"
                )
            print(f"  -> {report.headline()}")
    return 0


def _cmd_cost(args: argparse.Namespace) -> int:
    from arlab.cost import table

    with RunStore(args.db) as store:
        grouped = _runs_by_agent(store, with_steps=True)
    runs = grouped.get(args.agent)
    if not runs:
        print(f"no runs for {args.agent}; try: lab run --agent {args.agent}", file=sys.stderr)
        return 1
    print(table(runs))
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    if args.sample:
        out = args.out or (DEFAULT_EXPORT_DIR / "sample" / "sample-export.json")
        path = write_export(build_sample(), out, also_latest=False)
        print(f"wrote {path}")
        return 0

    tasks = build_suite()
    task_map = {t.task_id: t for t in tasks}
    with RunStore(args.db) as store:
        sweeps = store.sweeps()
        grouped = _runs_by_agent(store, with_steps=True)
        if not grouped:
            print("no completed runs; try: lab run", file=sys.stderr)
            return 1
        reports = []
        for agent_id, runs in sorted(grouped.items()):
            try:
                reports.append(
                    evaluate_gate(
                        runs,
                        task_map,
                        agent_id=agent_id,
                        k=args.gate_k,
                        note=_provenance([agent_id])[1],
                    )
                )
            except ValueError:
                continue
        all_runs = [r for runs in grouped.values() for r in runs]
        source, notes = _provenance(sorted(grouped))
        metrics: dict[str, Any] = build_metrics(grouped, reports)
        doc = build_export(
            tasks=tasks,
            sweeps=sweeps,
            runs=all_runs,
            metrics=metrics,
            source=source,
            notes=notes,
            include_steps=not args.no_steps,
        )
        # Only the default output updates latest.json. A named --out must never
        # silently replace the file a front end is reading.
        out = args.out or (DEFAULT_EXPORT_DIR / "latest.json")
        path = write_export(doc, out, also_latest=args.out is None)
        print(f"wrote {path}  ({path.stat().st_size // 1024} KiB, {len(all_runs)} runs)")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
