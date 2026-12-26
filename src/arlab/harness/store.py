"""Durable, resumable run store on SQLite.

The design target is blunt: **kill the process at any moment and restart it, and
the sweep continues from where it was, without double-counting and without a
corrupt row.**

How that is achieved:

* **Deterministic run ids.** ``<sweep_id>:<task_id>:<trial_index>``. The same
  work always lands on the same primary key, so a re-run overwrites rather than
  appends. Writes are ``INSERT OR REPLACE``.
* **One transaction per run.** The run row, its steps and its log entries commit
  together. A reader never sees a run whose steps are half written.
* **WAL plus full sync.** Survives a hard kill and a reboot.
* **Recovery on open.** Any run left ``running`` by a killed process is reset to
  ``pending`` and its partial steps deleted, so it is retried cleanly.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from arlab.records import Reward, Run, Step, Sweep, ToolCall

DEFAULT_DB_PATH = Path("runs/lab.sqlite3")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sweeps (
    sweep_id        TEXT PRIMARY KEY,
    agent_id        TEXT NOT NULL,
    agent_config    TEXT NOT NULL,
    suite_id        TEXT NOT NULL,
    trials_per_task INTEGER NOT NULL,
    seed            INTEGER NOT NULL,
    reward_basis    TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    status          TEXT NOT NULL,
    cost_cap_usd    REAL NOT NULL DEFAULT 0,
    step_cap        INTEGER NOT NULL DEFAULT 30
);
CREATE TABLE IF NOT EXISTS runs (
    run_id            TEXT PRIMARY KEY,
    sweep_id          TEXT NOT NULL,
    task_id           TEXT NOT NULL,
    agent_id          TEXT NOT NULL,
    trial_index       INTEGER NOT NULL,
    seed              INTEGER NOT NULL,
    status            TEXT NOT NULL,
    started_at        TEXT,
    ended_at          TEXT,
    duration_ms       INTEGER NOT NULL DEFAULT 0,
    reward            TEXT NOT NULL DEFAULT '{}',
    failure_modes     TEXT NOT NULL DEFAULT '[]',
    policy_violations TEXT NOT NULL DEFAULT '[]',
    n_steps           INTEGER NOT NULL DEFAULT 0,
    n_tool_calls      INTEGER NOT NULL DEFAULT 0,
    tokens_in         INTEGER NOT NULL DEFAULT 0,
    tokens_out        INTEGER NOT NULL DEFAULT 0,
    cost_usd          REAL NOT NULL DEFAULT 0,
    stop_reason       TEXT NOT NULL DEFAULT 'finished',
    db_diff           TEXT NOT NULL DEFAULT '[]',
    gate              TEXT,
    error             TEXT,
    FOREIGN KEY (sweep_id) REFERENCES sweeps (sweep_id)
);
CREATE INDEX IF NOT EXISTS runs_by_sweep ON runs (sweep_id, status);
CREATE INDEX IF NOT EXISTS runs_by_task ON runs (sweep_id, task_id);
CREATE TABLE IF NOT EXISTS steps (
    run_id        TEXT NOT NULL,
    step_index    INTEGER NOT NULL,
    kind          TEXT NOT NULL,
    t_ms          INTEGER NOT NULL DEFAULT 0,
    tool_name     TEXT,
    arguments     TEXT,
    ok            INTEGER,
    error_code    TEXT,
    message       TEXT,
    latency_ms    INTEGER,
    result_digest TEXT,
    role          TEXT,
    text          TEXT,
    confidence    REAL,
    retry_of      INTEGER,
    PRIMARY KEY (run_id, step_index),
    FOREIGN KEY (run_id) REFERENCES runs (run_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts       TEXT NOT NULL,
    level    TEXT NOT NULL,
    sweep_id TEXT,
    run_id   TEXT,
    event    TEXT NOT NULL,
    detail   TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS events_by_sweep ON events (sweep_id, event_id);
"""

#: Bumped when the SQLite shape changes. Independent of the export schema.
STORE_VERSION = "1"


def run_id_for(sweep_id: str, task_id: str, trial_index: int) -> str:
    """Return the deterministic run id for one unit of work."""
    return f"{sweep_id}:{task_id}:{trial_index}"


def _now() -> str:
    """Return the current UTC time, ISO-8601, to the second."""
    return datetime.now(UTC).isoformat(timespec="seconds")


class RunStore:
    """SQLite-backed store for sweeps, runs, steps and events."""

    def __init__(self, path: Path | str = DEFAULT_DB_PATH) -> None:
        """Open (and create if needed) the store at ``path``."""
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, isolation_level=None, timeout=30.0)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=FULL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(_SCHEMA)
        self.conn.execute(
            "INSERT OR IGNORE INTO meta (key, value) VALUES ('store_version', ?)",
            (STORE_VERSION,),
        )

    def close(self) -> None:
        """Close the connection."""
        self.conn.close()

    def __enter__(self) -> RunStore:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run a block inside one transaction, rolling back on any exception."""
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")

    # -- logging --------------------------------------------------------

    def log(
        self,
        event: str,
        *,
        level: str = "info",
        sweep_id: str | None = None,
        run_id: str | None = None,
        **detail: Any,
    ) -> None:
        """Append a structured event."""
        self.conn.execute(
            "INSERT INTO events (ts, level, sweep_id, run_id, event, detail)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (_now(), level, sweep_id, run_id, event, json.dumps(detail, default=str)),
        )

    def events(self, sweep_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        """Return recent events, newest last."""
        if sweep_id:
            rows = self.conn.execute(
                "SELECT * FROM events WHERE sweep_id = ? ORDER BY event_id DESC LIMIT ?",
                (sweep_id, limit),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM events ORDER BY event_id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    # -- sweeps ---------------------------------------------------------

    def upsert_sweep(self, sweep: Sweep) -> None:
        """Insert or update a sweep row."""
        self.conn.execute(
            "INSERT OR REPLACE INTO sweeps (sweep_id, agent_id, agent_config, suite_id,"
            " trials_per_task, seed, reward_basis, created_at, status, cost_cap_usd, step_cap)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                sweep.sweep_id,
                sweep.agent_id,
                json.dumps(sweep.agent_config, sort_keys=True),
                sweep.suite_id,
                sweep.trials_per_task,
                sweep.seed,
                json.dumps(list(sweep.reward_basis)),
                sweep.created_at or _now(),
                sweep.status,
                sweep.cost_cap_usd,
                sweep.step_cap,
            ),
        )

    def set_sweep_status(self, sweep_id: str, status: str) -> None:
        """Set a sweep's lifecycle status."""
        self.conn.execute("UPDATE sweeps SET status = ? WHERE sweep_id = ?", (status, sweep_id))

    def get_sweep(self, sweep_id: str) -> Sweep | None:
        """Return a sweep, or ``None``."""
        row = self.conn.execute("SELECT * FROM sweeps WHERE sweep_id = ?", (sweep_id,)).fetchone()
        return _row_to_sweep(row) if row else None

    def sweeps(self) -> list[Sweep]:
        """Return every sweep, oldest first."""
        rows = self.conn.execute("SELECT * FROM sweeps ORDER BY created_at").fetchall()
        return [_row_to_sweep(r) for r in rows]

    # -- runs -----------------------------------------------------------

    def completed_run_ids(self, sweep_id: str) -> set[str]:
        """Return the ids of runs already finished for this sweep."""
        rows = self.conn.execute(
            "SELECT run_id FROM runs WHERE sweep_id = ? AND status = 'completed'", (sweep_id,)
        ).fetchall()
        return {r["run_id"] for r in rows}

    def spend_so_far(self, sweep_id: str) -> float:
        """Return total recorded cost for a sweep, in US dollars."""
        row = self.conn.execute(
            "SELECT COALESCE(SUM(cost_usd), 0.0) AS s FROM runs WHERE sweep_id = ?", (sweep_id,)
        ).fetchone()
        return float(row["s"])

    def claim_run(self, run: Run) -> None:
        """Mark a run as in progress, clearing any partial steps from before."""
        with self.transaction() as conn:
            conn.execute("DELETE FROM steps WHERE run_id = ?", (run.run_id,))
            run.status = "running"
            run.started_at = run.started_at or _now()
            _insert_run(conn, run)

    def save_run(self, run: Run) -> None:
        """Persist a finished run and all of its steps in one transaction."""
        with self.transaction() as conn:
            conn.execute("DELETE FROM steps WHERE run_id = ?", (run.run_id,))
            _insert_run(conn, run)
            conn.executemany(
                "INSERT OR REPLACE INTO steps (run_id, step_index, kind, t_ms, tool_name,"
                " arguments, ok, error_code, message, latency_ms, result_digest, role, text,"
                " confidence, retry_of) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                [_step_params(run.run_id, s) for s in run.steps],
            )

    def set_gate(self, run_id: str, gate: dict[str, Any] | None) -> None:
        """Attach (or clear) a handoff-gate decision on a run."""
        self.conn.execute(
            "UPDATE runs SET gate = ? WHERE run_id = ?",
            (json.dumps(gate) if gate is not None else None, run_id),
        )

    def load_runs(
        self,
        sweep_id: str | None = None,
        *,
        with_steps: bool = True,
        status: str = "completed",
    ) -> list[Run]:
        """Return runs, optionally for one sweep, optionally with their steps."""
        sql = "SELECT * FROM runs WHERE status = ?"
        params: list[Any] = [status]
        if sweep_id:
            sql += " AND sweep_id = ?"
            params.append(sweep_id)
        sql += " ORDER BY task_id, trial_index"
        runs = [_row_to_run(r) for r in self.conn.execute(sql, params).fetchall()]
        if with_steps:
            for run in runs:
                run.steps = self.load_steps(run.run_id)
        return runs

    def load_steps(self, run_id: str) -> list[Step]:
        """Return a run's steps, in order."""
        rows = self.conn.execute(
            "SELECT * FROM steps WHERE run_id = ? ORDER BY step_index", (run_id,)
        ).fetchall()
        return [_row_to_step(r) for r in rows]

    # -- recovery -------------------------------------------------------

    def recover(self) -> int:
        """Reset runs a killed process left mid-flight.

        Any run still marked ``running`` had no chance to commit its result, so
        its partial steps are deleted and it is put back to ``pending``. The
        deterministic run id means the retry overwrites the same row.

        Returns:
            How many runs were reset.
        """
        rows = self.conn.execute("SELECT run_id FROM runs WHERE status = 'running'").fetchall()
        if not rows:
            return 0
        ids = [r["run_id"] for r in rows]
        with self.transaction() as conn:
            conn.executemany("DELETE FROM steps WHERE run_id = ?", [(i,) for i in ids])
            conn.executemany(
                "UPDATE runs SET status = 'pending', started_at = NULL WHERE run_id = ?",
                [(i,) for i in ids],
            )
        self.log("recovered_interrupted_runs", count=len(ids), run_ids=ids[:20])
        return len(ids)


# ---------------------------------------------------------------------------
# row <-> record
# ---------------------------------------------------------------------------


def _insert_run(conn: sqlite3.Connection, run: Run) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO runs (run_id, sweep_id, task_id, agent_id, trial_index, seed,"
        " status, started_at, ended_at, duration_ms, reward, failure_modes, policy_violations,"
        " n_steps, n_tool_calls, tokens_in, tokens_out, cost_usd, stop_reason, db_diff, gate,"
        " error) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            run.run_id,
            run.sweep_id,
            run.task_id,
            run.agent_id,
            run.trial_index,
            run.seed,
            run.status,
            run.started_at,
            run.ended_at,
            run.duration_ms,
            json.dumps(run.reward.to_json()),
            json.dumps(run.failure_modes),
            json.dumps(run.policy_violations),
            len(run.steps),
            run.n_tool_calls,
            run.tokens_in,
            run.tokens_out,
            run.cost_usd,
            run.stop_reason,
            json.dumps(run.db_diff),
            json.dumps(run.gate) if run.gate else None,
            run.error,
        ),
    )


def _step_params(run_id: str, s: Step) -> tuple[Any, ...]:
    tc = s.tool_call
    return (
        run_id,
        s.index,
        s.kind,
        s.t_ms,
        tc.name if tc else None,
        json.dumps(tc.arguments) if tc else None,
        int(tc.ok) if tc else None,
        tc.error_code if tc else None,
        tc.message if tc else None,
        tc.latency_ms if tc else None,
        tc.result_digest if tc else None,
        s.role,
        s.text,
        s.confidence,
        s.retry_of,
    )


def _row_to_sweep(row: sqlite3.Row) -> Sweep:
    return Sweep(
        sweep_id=row["sweep_id"],
        agent_id=row["agent_id"],
        agent_config=json.loads(row["agent_config"]),
        suite_id=row["suite_id"],
        trials_per_task=row["trials_per_task"],
        seed=row["seed"],
        reward_basis=tuple(json.loads(row["reward_basis"])),
        created_at=row["created_at"],
        status=row["status"],
        cost_cap_usd=row["cost_cap_usd"],
        step_cap=row["step_cap"],
    )


def _row_to_run(row: sqlite3.Row) -> Run:
    reward_json = json.loads(row["reward"]) or {}
    return Run(
        run_id=row["run_id"],
        sweep_id=row["sweep_id"],
        task_id=row["task_id"],
        agent_id=row["agent_id"],
        trial_index=row["trial_index"],
        seed=row["seed"],
        status=row["status"],
        started_at=row["started_at"],
        ended_at=row["ended_at"],
        duration_ms=row["duration_ms"],
        reward=Reward(
            db=reward_json.get("db", 0),
            comm=reward_json.get("comm", 0),
            policy=reward_json.get("policy", 0),
            basis=tuple(reward_json.get("basis", ("db", "comm"))),
            total=reward_json.get("total", 0),
            detail=reward_json.get("detail", {}),
        ),
        failure_modes=json.loads(row["failure_modes"]),
        policy_violations=json.loads(row["policy_violations"]),
        tokens_in=row["tokens_in"],
        tokens_out=row["tokens_out"],
        cost_usd=row["cost_usd"],
        stop_reason=row["stop_reason"],
        db_diff=json.loads(row["db_diff"]),
        gate=json.loads(row["gate"]) if row["gate"] else None,
        error=row["error"],
    )


def _row_to_step(row: sqlite3.Row) -> Step:
    tool_call = None
    if row["tool_name"]:
        tool_call = ToolCall(
            name=row["tool_name"],
            arguments=json.loads(row["arguments"] or "{}"),
            ok=bool(row["ok"]),
            error_code=row["error_code"],
            message=row["message"] or "",
            latency_ms=row["latency_ms"] or 0,
            result_digest=row["result_digest"] or "",
        )
    return Step(
        index=row["step_index"],
        kind=row["kind"],
        t_ms=row["t_ms"],
        tool_call=tool_call,
        role=row["role"],
        text=row["text"] or "",
        confidence=row["confidence"],
        retry_of=row["retry_of"],
    )
