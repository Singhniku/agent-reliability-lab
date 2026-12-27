"""Versioned JSON export of runs, steps and metrics.

One document per export, written to a predictable path, so a front end can be
built against it without reading the Python. The shape is documented in
``SCHEMA.md``; :data:`arlab.records.SCHEMA_VERSION` moves with it.

Layout is flat arrays plus ids rather than nesting, because the consumer is a
browser: ``tasks``, ``sweeps``, ``runs`` and ``metrics`` are each indexable in
one pass.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from arlab.domain.policy_rules import RULES
from arlab.domain.seed import DOMAIN_NAME, DOMAIN_VERSION
from arlab.domain.tools import TOOLS
from arlab.records import SCHEMA_VERSION, Run, Sweep
from arlab.tasks.schema import Task

#: Where exports land unless told otherwise.
DEFAULT_EXPORT_DIR = Path("exports")
#: The file a front end can hard-code.
LATEST_NAME = "latest.json"


def domain_block() -> dict[str, Any]:
    """Return the domain description: tools and policy rules."""
    return {
        "name": DOMAIN_NAME,
        "version": DOMAIN_VERSION,
        "tools": [
            {
                "name": spec.name,
                "kind": spec.kind,
                "description": spec.description,
                "parameters": spec.parameters,
                "required": list(spec.required),
                "can_fail": spec.can_fail,
            }
            for spec in TOOLS.values()
        ],
        "policy_rules": [{"id": r.rule_id, "title": r.title, "summary": r.summary} for r in RULES],
    }


def build_export(
    *,
    tasks: list[Task],
    sweeps: list[Sweep],
    runs: list[Run],
    metrics: dict[str, Any] | None = None,
    source: str = "stub",
    notes: str = "",
    include_steps: bool = True,
) -> dict[str, Any]:
    """Assemble one export document.

    Args:
        tasks: Every task referenced by ``runs``.
        sweeps: Every sweep referenced by ``runs``.
        runs: The runs to export.
        metrics: A metrics block from :mod:`arlab.metrics`, or ``None``.
        source: ``stub`` (scripted agents), ``live`` (language models), ``mixed``
            (both) or ``synthetic_sample``. A consumer should refuse to present a
            ``synthetic_sample`` export as a result.
        notes: Free text shown with the export.
        include_steps: Set ``False`` to export a compact run index.

    Returns:
        A JSON-serialisable dict.
    """
    return {
        "schema_version": SCHEMA_VERSION,
        "export": {
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "generator": "agent-reliability-lab 0.1.0",
            "source": source,
            "is_real_data": source in {"stub", "live", "mixed"},
            "notes": notes,
            "counts": {"tasks": len(tasks), "sweeps": len(sweeps), "runs": len(runs)},
        },
        "domain": domain_block(),
        "tasks": [t.to_json() for t in tasks],
        "sweeps": [s.to_json() for s in sweeps],
        "runs": [r.to_json(include_steps=include_steps) for r in runs],
        "metrics": metrics or {},
    }


def write_export(doc: dict[str, Any], path: Path, also_latest: bool = True) -> Path:
    """Write ``doc`` to ``path``, atomically, and optionally update ``latest.json``.

    The write goes to a temporary file in the same directory and is then renamed,
    so a reader never sees a half-written export.

    Returns:
        The path written.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2, sort_keys=False), encoding="utf-8")
    tmp.replace(path)
    if also_latest and path.name != LATEST_NAME:
        latest = path.parent / LATEST_NAME
        tmp2 = latest.with_suffix(".tmp")
        tmp2.write_text(json.dumps(doc, indent=2, sort_keys=False), encoding="utf-8")
        tmp2.replace(latest)
    return path
