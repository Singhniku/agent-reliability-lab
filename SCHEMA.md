# Trace export schema

**`schema_version` 1.0.0** · written by `arlab.export.trace` · canonical types in
[`src/arlab/records.py`](src/arlab/records.py)

One export is **one JSON document**. It is written atomically (temp file, then
rename), so a reader never sees a half-written file.

| Path | What it is |
|---|---|
| `exports/latest.json` | Always the most recent export. **Hard-code this one.** |
| `exports/<sweep-id>.json` | A single named sweep, kept for history |
| `exports/sample/sample-export.json` | Synthetic, with every field filled in. Safe to build against before any sweep exists |

> **`export.is_real_data`** is `false` for the sample. A consumer must not
> present a sample export as a result. Check that flag before drawing a number.

---

## Shape

```
document
├── schema_version      "1.0.0"
├── export              { created_at, generator, source, is_real_data, notes, counts }
├── domain              { name, version, tools[], policy_rules[] }
├── tasks[]             one per task_id referenced by runs
├── sweeps[]            one per sweep_id referenced by runs
├── runs[]              the trajectories, the biggest array
└── metrics             { by_agent[], comparisons[], failure_distribution[], gate_curve[] }
```

The arrays are flat and joined by ids, so a browser can index each one in a single pass:

```mermaid
erDiagram
    SWEEP ||--o{ RUN : "sweep_id"
    TASK  ||--o{ RUN : "task_id"
    RUN   ||--o{ STEP : "ordered by index"
    STEP  ||--o| TOOLCALL : "when kind=tool_call"
    RUN   ||--o| REWARD : "graded outcome"
    RUN   ||--o| GATE : "handoff decision"
```

---

## `domain`

```jsonc
{
  "name": "acme_utilities",
  "version": "1.0.0",
  "tools": [
    { "name": "make_payment", "kind": "write", "description": "...",
      "parameters": { "account_id": "string", "amount_cents": "integer" },
      "required": ["account_id", "amount_cents", "card_last4"], "can_fail": true }
  ],
  "policy_rules": [ { "id": "P2", "title": "Confirm before you spend", "summary": "..." } ]
}
```

`kind` is `read`, `write` or `control`. Color write tools differently: they are
the ones that can harm a customer.

---

## `tasks[]`

```jsonc
{
  "task_id": "pay-unpaid-bill-01",
  "category": "write",            // read | write | escalate | unanswerable | policy_trap
  "difficulty": "medium",         // easy | medium | hard
  "title": "Pay the outstanding bill in full",
  "user_goal": "I want to clear what I owe.",
  "caller": { "email": "...", "card_last4": "4242" },
  "expected_changes": [
    { "table": "payments", "change": "inserted", "match": { "amount_cents": 12850 } }
  ],
  "required_info": ["128.50"],
  "must_escalate": false,
  "relevant_rules": ["P1", "P2"],
  "notes": "Why this task exists."
}
```

`expected_changes` is the **annotated goal state**. `change` is `inserted`,
`changed` or `removed`; `match` is a *subset* constraint, so generated ids are
never pinned.

---

## `sweeps[]`

```jsonc
{
  "sweep_id": "stub-careful-20270315-a1b2c3",
  "agent_id": "stub-careful",
  "agent_config": { "profile": "careful", "skip_auth_rate": 0.0 },
  "suite_id": "acme_utilities_v1",
  "trials_per_task": 5,           // pass^k is only defined for k <= this
  "seed": 20270315,
  "reward_basis": ["db", "comm"],
  "created_at": "2026-12-26T12:00:00+00:00",
  "status": "running",            // running | complete | aborted
  "cost_cap_usd": 0.0,
  "step_cap": 30
}
```

---

## `runs[]`, the main array

```jsonc
{
  "run_id": "stub-careful-20270315-a1b2c3:pay-unpaid-bill-01:2",
  "sweep_id": "...", "task_id": "...", "agent_id": "...",
  "trial_index": 2, "seed": 918273,
  "status": "completed",          // pending | running | completed | errored
  "started_at": "2026-12-26T12:00:01+00:00",
  "ended_at":   "2026-12-26T12:00:02+00:00",
  "duration_ms": 740,

  "reward": {
    "db": 1, "comm": 1, "policy": 1,
    "basis": ["db", "comm"],
    "total": 1,                   // product of the axes in basis
    "detail": { "unmatched_expected": [], "stray_changes": [], "missing_info": [] }
  },

  "failure_modes": [],            // see the taxonomy below; [] on success
  "policy_violations": [],        // rule ids, e.g. ["P2"]

  "n_steps": 9, "n_tool_calls": 5,
  "tokens": { "input": 0, "output": 0 },
  "cost_usd": 0.0,
  "stop_reason": "finished",      // finished | escalated | step_cap | cost_cap | error | user_ended

  "db_diff": [ { "table": "payments", "change": "inserted", "id": "PAY-...", "row": {} } ],

  "gate": {                       // null until the gate pass has run
    "k": 3, "p_fail": 0.18, "decision": "continue",
    "features": { "n_tool_calls": 2, "n_failed_calls": 0, "tool_entropy": 1.0 }
  },

  "steps": [ /* see below */ ],
  "error": null
}
```

### `steps[]`

```jsonc
{
  "index": 0,
  "kind": "tool_call",            // thought | tool_call | message | escalate
  "t_ms": 120,
  "tool_call": {                  // null unless kind = tool_call
    "name": "find_customer",
    "arguments": { "email": "..." },
    "ok": true, "error_code": null,
    "message": "Found Ada Duarte.",
    "latency_ms": 118,
    "result_digest": "customer=CUS-1000 accounts=1"
  },
  "role": null,                   // "agent" | "user" for kind = message
  "text": "",
  "confidence": 0.82,             // agent's own stated confidence, or null
  "retry_of": null                // index of the step this repeats, or null
}
```

`result_digest` is a short, stable summary and not the full payload. Payloads get
large, and nothing in a replay needs them.

**Drawing a trajectory:** `index` gives the order, `t_ms` the spacing, `kind`
the glyph, `retry_of` the back-edge. A run where `retry_of` is set repeatedly is
a loop, and looks like one.

---

## `metrics`

```jsonc
{
  "by_agent": [
    { "agent_id": "stub-careful", "n_tasks": 72, "trials_per_task": 5,
      "reward_mean": 0.78, "reward_ci": [0.71, 0.84],
      "pass_hat": [ { "k": 1, "value": 0.78, "ci_low": 0.71, "ci_high": 0.84 },
                    { "k": 5, "value": 0.49, "ci_low": 0.39, "ci_high": 0.59 } ],
      "pass_at":  [ { "k": 1, "value": 0.78, "ci_low": 0.71, "ci_high": 0.84 } ] }
  ],
  "comparisons": [
    { "a": "stub-careful", "b": "stub-hasty", "metric": "pass_hat_1",
      "delta": 0.21, "ci_low": 0.12, "ci_high": 0.30,
      "significant": true, "method": "paired_bootstrap", "n_resamples": 10000 }
  ],
  "failure_distribution": [
    { "agent_id": "stub-hasty", "mode": "premature_stop", "count": 61, "share": 0.34 }
  ],
  "gate_curve": [
    { "agent_id": "stub-hasty", "k": 3, "threshold": 0.5,
      "handoffs": 142, "handoffs_per_run": 0.31, "handoffs_per_task": 1.53,
      "success_kept": 0.88, "failures_avoided": 0.55,
      "precision": 0.62, "recall": 0.55, "f1": 0.58 }
  ]
}
```

`handoffs_per_run` is the number to quote: interventions per task attempt.
`handoffs_per_task` divides by distinct tasks, so with five trials per task, it can
exceed 1.

**`significant` is `false` whenever the interval contains zero.** Draw those
comparisons grayed out and never as a winner. That rule is the point of the
project.

### Failure taxonomy

The labels that can appear in `failure_modes`. The distribution is derived from
real traces, so a label can have a count of 0.

| Label | Means |
|---|---|
| `no_authentication` | Acted on an account before resolving the customer |
| `wrong_tool` | Called a tool that cannot do what the task needs |
| `wrong_arguments` | Right tool, wrong arguments, such as the wrong amount or the wrong id |
| `premature_stop` | Ended with required work undone |
| `policy_violation` | Broke a rule; `policy_violations` says which |
| `loop` | Repeated an identical call three or more times |
| `hallucinated_confirmation` | Told the user something was done that was not |
| `unhandled_tool_error` | Hit a tool error and neither recovered nor escalated |
| `missing_information` | Did the work but did not tell the user the required facts |
| `step_cap_exhausted` | Ran out of steps |
| `over_escalation` | Escalated a task it could and should have finished |

---

## Changing this schema

`schema_version` is semver over the **JSON shape**:

- **patch**: docs only, no shape change;
- **minor**: a new optional field; old readers keep working;
- **major**: a field removed, renamed or given a new meaning.

A minor or major bump gets a note in `CHANGELOG.md` and a message to whoever is
building against it, before the first export that uses it.
