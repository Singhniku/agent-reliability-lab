# Changelog

Dates are the day the work landed. `schema_version` below refers to the trace
export documented in [`SCHEMA.md`](SCHEMA.md); it is versioned independently of
the package.

## Unreleased

### Added — 2026-12-30

- **Documentation site**, `docs/index.html`: 19 pages with animated diagrams,
  replayable real calls and charts that can be operated. A cartoon caller,
  robot and marker act out a real result, the 93 jobs sit on a globe that can
  be spun, and a guided tour walks the pages. Dark and light looks. One file,
  no server, built by `make docs`. Every number comes from the run stores
  through `make docs-data`.
- **The portfolio's calm colours**, light by default with an evening version,
  replacing the dark blue look. The switch shares the portfolio's saved choice
  (2026-12-31).
- **README and tutorial rewritten** in plain first person. Some claims were
  corrected against the code and data: how much narrower run-level ranges are,
  which model scores the early warning table's last column, the tool count, the
  graphics note and the export sizes (2026-12-31).
- **Removed `tutorial/explainer.html`.** The documentation site and the README
  cover the same ground (2026-12-31).
- **One font (Cabin)**, the portfolio's corners, one spacing value and a plain-language
  pass over the page text, then a second one that removed repeated
  instructions (2026-12-31).
- **README pictures**, generated from the same numbers.
- **A blind spot of the grader is now written down.** One passing call told the
  caller a wrong balance; only the monthly figure was checked. Scores are
  unchanged.

### Added — 2026-12-30

- **Results for all three local models**, 1,395 runs: Llama 3.2 3B, Qwen 2.5 3B
  and Qwen 2.5 7B. See *Three real models* in the README.
- **`scripts/gate_interval.py`** puts a range on the gate's AUC by resampling
  whole tasks, so "better than chance" is only said when the range stays above
  0.5.

### Fixed — 2026-12-30

- **A badly formed payment amount no longer loses the run.** When a model sent
  `""` or `"null"` as the amount, the tool rejected it but the payment-confirmation
  check crashed while grading, so the run was stored as `errored` and left out of
  the results. It now grades like a missing amount. Runs that had already
  finished score the same as before.

### Added — 2026-12-28

- **First results from a real model.** Qwen 2.5 7B through Ollama, all 465 runs:
  pass^1 0.116, pass^5 0.000. See *A real model* in the README.

### Fixed — 2026-12-27

- **An export now says which kind of agent produced it.** A model's runs were
  exported as `source: "stub"` with the scripted agent's note. The source and
  note come from the agent ids: `stub`, `live`, or `mixed` when both are present.

### Added — 2026-12-26

- **Domain.** Acme Utilities: a seeded, snapshot-able database, 12 mock tools
  over it (5 read, 7 write) plus `escalate_to_human`, and `policy.md` with eight
  rules, each with a detector that reads a trajectory. Tools deliberately do not
  enforce the policy.
- **Task suite** `acme_utilities_v1`: 93 tasks across read, write, escalate,
  unanswerable and policy-trap categories, generated from the seeded data. Its
  acceptance test is that a perfect oracle solves all 93.
- **Harness.** Durable SQLite store with deterministic run ids, one transaction
  per run, WAL plus full sync, and recovery of runs a killed process left
  mid-flight. Step cap, hard dollar cap, retry with backoff, structured logging,
  and a `SIGINT` that finishes the run in flight.
- **Scripted agent** with three profiles, documented as a controlled failure
  generator rather than a model.
- **Metrics.** `pass^k` and `pass@k` per τ-bench, intervals bootstrapped over
  tasks, and a paired bootstrap that marks a difference undecided when its
  interval contains zero.
- **Failure taxonomy** of 11 labels, derived from the traces and reporting its
  own unclassified rate.
- **Handoff gate.** Features from the first k steps into a ridge logistic
  regression fitted here, scored out of fold with whole tasks held out, reported
  as success-kept against interventions-spent with a random-handoff baseline.
- **Trace export, `schema_version` 1.0.0.** Documented in `SCHEMA.md`, with a
  synthetic sample at `exports/sample/sample-export.json` exercising every field
  and every taxonomy label.
- **Cost estimator** (`lab cost`) projecting a model-backed sweep from measured
  trace shapes against published list prices.
- 193 tests and a `make eval` smoke test that runs the whole pipeline in under a
  minute with no model calls.

### Fixed — 2026-12-26

- The data seed parameter had no effect: every value was derived from the row
  index, so `build_database(7)` and `build_database(8)` were identical. Caught
  by a test. Names, balances, readings and priority flags now come from the RNG,
  so a second seed gives a genuinely different population.
- `lab export --out …` also overwrote `exports/latest.json`, which could replace
  the file a front end was reading. `--out` now writes only where it is told.
- A paired comparison printed its interval with the signs of the losing
  direction when the second agent won.

## Schema history

| Version | Date | Change |
|---|---|---|
| 1.0.0 | 2026-12-26 | First published schema |

Changing the schema: **patch** for docs only, **minor** for a new optional
field, **major** for a field removed, renamed or redefined. A minor or major
bump is announced to whoever is building against it before the first export
that uses it.
