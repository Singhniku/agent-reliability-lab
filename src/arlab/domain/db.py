"""In-memory, snapshot-able database for the Acme Utilities domain.

The database is deliberately plain: a dict of tables, each a list of row dicts,
all JSON-serialisable. That makes three things cheap, and those three things are
the whole reason the harness can grade anything at all:

1. **Snapshot** - deep-copy the state before a run.
2. **Diff** - compare the state after a run against an annotated goal state.
3. **Export** - dump a diff straight into the trace JSON with no adapters.

Grading compares the final database against the annotated goal state, following
tau-bench (arXiv 2406.12045): "compares the database state at the end of a
conversation with the annotated goal state" (arxiv.org/abs/2406.12045, read
2026-12-26). The tasks and schema here are this project's own.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any

Row = dict[str, Any]
Table = list[Row]

#: Tables a task's goal state may constrain. Keeping this explicit stops a task
#: from silently depending on a table nobody annotated.
GRADED_TABLES: tuple[str, ...] = (
    "accounts",
    "bills",
    "payments",
    "meter_readings",
    "payment_plans",
    "appointments",
    "credits",
    "outage_reports",
)


@dataclass
class Database:
    """A seeded utility-company database.

    Attributes:
        tables: Table name to list of rows.
        write_log: Every mutation applied, in order, for auditing a run.
    """

    tables: dict[str, Table] = field(default_factory=dict)
    write_log: list[dict[str, Any]] = field(default_factory=list)

    # -- access ---------------------------------------------------------

    def rows(self, table: str) -> Table:
        """Return the live rows of ``table``.

        Raises:
            KeyError: If the table does not exist.
        """
        if table not in self.tables:
            raise KeyError(f"unknown table: {table}")
        return self.tables[table]

    def find(self, table: str, **where: Any) -> Table:
        """Return every row of ``table`` matching all ``where`` equality filters."""
        return [r for r in self.rows(table) if all(r.get(k) == v for k, v in where.items())]

    def one(self, table: str, **where: Any) -> Row | None:
        """Return the single matching row, or ``None`` if there is no match."""
        found = self.find(table, **where)
        return found[0] if found else None

    # -- mutation -------------------------------------------------------

    def insert(self, table: str, row: Row) -> Row:
        """Append ``row`` to ``table`` and record the write."""
        self.rows(table).append(row)
        self.write_log.append({"op": "insert", "table": table, "row": copy.deepcopy(row)})
        return row

    def update(self, table: str, key: dict[str, Any], changes: Row) -> Row | None:
        """Apply ``changes`` to the first row of ``table`` matching ``key``.

        Returns:
            The updated row, or ``None`` when nothing matched.
        """
        row = self.one(table, **key)
        if row is None:
            return None
        before = {k: row.get(k) for k in changes}
        row.update(changes)
        self.write_log.append(
            {"op": "update", "table": table, "key": key, "before": before, "after": dict(changes)}
        )
        return row

    # -- snapshot / diff -------------------------------------------------

    def snapshot(self) -> dict[str, Table]:
        """Return a deep copy of the tables, with no write log."""
        return copy.deepcopy(self.tables)

    def restore(self, snap: dict[str, Table]) -> None:
        """Replace the tables with a deep copy of ``snap`` and clear the write log."""
        self.tables = copy.deepcopy(snap)
        self.write_log = []

    def fingerprint(self, tables: tuple[str, ...] = GRADED_TABLES) -> str:
        """Return a stable JSON fingerprint of the graded tables."""
        subset = {t: self.tables.get(t, []) for t in tables}
        return json.dumps(subset, sort_keys=True, separators=(",", ":"))

    def diff_against(
        self, before: dict[str, Table], tables: tuple[str, ...] = GRADED_TABLES
    ) -> list[dict[str, Any]]:
        """Return the row-level changes between ``before`` and the current state.

        Only ``tables`` are compared, and rows are matched on their first key,
        which is the table's id column by construction in :mod:`arlab.domain.seed`.

        Returns:
            A list of change records, each with ``table``, ``change`` (one of
            ``inserted``, ``removed``, ``changed``), ``id`` and the fields that moved.
        """
        changes: list[dict[str, Any]] = []
        for table in tables:
            old = {_row_id(r): r for r in before.get(table, [])}
            new = {_row_id(r): r for r in self.tables.get(table, [])}
            for rid in new.keys() - old.keys():
                changes.append({"table": table, "change": "inserted", "id": rid, "row": new[rid]})
            for rid in old.keys() - new.keys():
                changes.append({"table": table, "change": "removed", "id": rid, "row": old[rid]})
            for rid in old.keys() & new.keys():
                fields = {
                    k: {"from": old[rid].get(k), "to": new[rid].get(k)}
                    for k in set(old[rid]) | set(new[rid])
                    if old[rid].get(k) != new[rid].get(k)
                }
                if fields:
                    changes.append(
                        {"table": table, "change": "changed", "id": rid, "fields": fields}
                    )
        changes.sort(key=lambda c: (c["table"], str(c["id"]), c["change"]))
        return changes


def _row_id(row: Row) -> Any:
    """Return a row's identity: its first ``*_id`` field, else the whole row as JSON."""
    for key in row:
        if key.endswith("_id"):
            return row[key]
    return json.dumps(row, sort_keys=True)
