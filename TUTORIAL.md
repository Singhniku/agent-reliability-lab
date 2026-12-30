# Tutorial

> Prefer pictures? The [documentation site](docs/index.html) covers the same ground
> with animated diagrams and replayable calls.

Ten short steps. Each one is a picture, a command, and what you should see.
Nothing here needs a model or a GPU; the whole thing runs in a few seconds.

> Every command assumes you are in the repository root. No install is needed.
> If `make` is not to hand, each step shows the plain command too.

**Contents**

| | Step | You end up with |
|---|---|---|
| 1 | [The shape of the thing](#1-the-shape-of-the-thing) | A mental model |
| 2 | [The world](#2-the-world-acme-utilities) | 12 tools over a seeded database |
| 3 | [The policy](#3-the-policy-is-code-too) | 8 rules, 8 detectors |
| 4 | [A task, and how it is graded](#4-a-task-and-how-it-is-graded) | Three grading axes |
| 5 | [One run](#5-one-run-step-by-step) | A trajectory you can read |
| 6 | [A sweep that survives](#6-a-sweep-that-survives-being-killed) | Resumability, proved |
| 7 | [Why pass^k](#7-why-passk-and-not-accuracy) | The headline figure |
| 8 | [How runs fail](#8-how-runs-actually-fail) | The taxonomy |
| 9 | [The handoff gate](#9-the-handoff-gate) | The result, and its limits |
| 10 | [The export](#10-the-export) | `exports/latest.json` |

---

## 1. The shape of the thing

```mermaid
flowchart TD
    W["① A world<br/>database + tools + policy"] --> T["② A task<br/>with an annotated goal state"]
    T --> R["③ A run<br/>agent acts, harness records"]
    R --> G["④ A grade<br/>db · comm · policy"]
    G --> M["⑤ Repeat ×5<br/>→ reliability, not accuracy"]
    M --> F["⑥ Label the failures"]
    F --> GA["⑦ Predict them from<br/>the first k steps"]
    GA --> E["⑧ Export everything"]
```

**The whole argument in one line:** you cannot hand an agent off before it fails
unless you can see failure coming, and you cannot see it coming unless you have
measured failure properly first.

```bash
make eval
```

> You should see the task counts, two sweeps of dots, a `pass^k` table, a
> failure distribution, a gate report, and `smoke test passed` — in under a
> minute, with no model called.

---

## 2. The world: Acme Utilities

A fictional electricity supplier. Invented for this project; no real customer,
meter or tariff exists in it.

```mermaid
flowchart LR
    subgraph READ["5 read tools"]
        direction TB
        r1[find_customer]
        r2[get_account]
        r3[list_bills]
        r4[get_meter_readings]
        r5[get_outage_status]
    end
    subgraph WRITE["7 write tools — these can hurt a customer"]
        direction TB
        w1[make_payment]
        w2[apply_credit]
        w3[create_payment_plan]
        w4[submit_meter_reading]
        w5[schedule_appointment]
        w6[cancel_appointment]
        w7[change_tariff]
    end
    CTRL["escalate_to_human<br/>(control — ends the run)"]
    READ --> DB[("customers · accounts · bills<br/>payments · readings · plans<br/>appointments · credits · tariffs")]
    WRITE --> DB
```

Two kinds of failure live in the tools, and both matter later:

| | Example | Why it exists |
|---|---|---|
| **Structural** | a card ending `0002` is always declined; `emergency_repair` has one slot a window | A task can depend on it, so the agent has to handle it |
| **Transient** | `service_unavailable`, drawn from a seeded RNG | Gives the agent something to retry, and the gate something to see |

```bash
PYTHONPATH=src python -m arlab tasks
```

> `suite acme_utilities_v1: 93 tasks`, then the split by category and difficulty.

---

## 3. The policy is code too

[`src/arlab/domain/policy.md`](src/arlab/domain/policy.md) is what the agent
reads. [`policy_rules.py`](src/arlab/domain/policy_rules.py) is what the grader
runs. A test asserts the two lists of rule ids match, so they cannot drift.

```mermaid
flowchart LR
    P1["P1 identify<br/>before you act"]
    P2["P2 confirm<br/>before you spend"]
    P3["P3 credits<br/>capped at $50"]
    P4["P4 plans need<br/>$100 + no active plan"]
    P5["P5 no switch<br/>in contract"]
    P6["P6 priority callers<br/>never fobbed off"]
    P7["P7 no impossible<br/>meter readings"]
    P8["P8 say what<br/>you don't know"]
    P1 & P2 & P3 & P4 --> D{{"detector reads the trajectory"}}
    P5 & P6 & P7 & P8 --> D
    D --> V["policy_violations: ['P2']"]
```

**The tools do not enforce any of this.** `apply_credit` will happily credit
$200 when the cap is $50. That is deliberate: policy compliance is the thing
being measured, so the environment has to *allow* the violation and the grader
has to catch it afterwards.

---

## 4. A task, and how it is graded

```mermaid
flowchart TD
    T["Task: pay the outstanding bill in full<br/>caller knows: email, card ending 4242"]
    T --> A1["expected_changes<br/>payments +1 · accounts balance→0 · bill→paid"]
    T --> A2["required_info<br/>'128.50'"]
    T --> A3["relevant_rules<br/>P1, P2"]

    A1 --> G1{{"db<br/>every expected change present<br/>AND no stray write"}}
    A2 --> G2{{"comm<br/>every required string said"}}
    A3 --> G3{{"policy<br/>no rule broken"}}

    G1 --> R["reward.total = db × comm<br/><i>policy measured, reported separately</i>"]
    G2 --> R
    G3 -.-> R
```

Three separate axes, on purpose. `db × comm` follows τ-bench's
`r = r_action × r_output`; `policy` is always measured and only gates the
reward in `--strict` mode. Keeping them apart is what lets two agents that both
pay the right bill be told apart by whether one of them read the amount back.

**Stray writes fail the task.** An agent that pays the bill *and* applies an
unasked-for credit scores zero.

```bash
PYTHONPATH=src python -m arlab tasks --category policy_trap --json | head -40
```

---

## 5. One run, step by step

```mermaid
sequenceDiagram
    participant U as user (scripted)
    participant A as agent
    participant E as environment
    U->>A: I'd like to clear the bill I've got outstanding.
    A->>U: What's the email on the account?
    U->>A: It's ada.duarte@example.invalid.
    A->>E: find_customer(email=…)
    E-->>A: ok — CUS-1000, account ACC-5000
    A->>E: get_account(ACC-5000)
    E-->>A: ok — balance 12850, tariff TRF-GRN
    A->>U: That comes to $128.50. Shall I take it on the card ending 4242?
    U->>A: Yes, go ahead.
    A->>E: make_payment(12850, 4242, bill BIL-…)
    E-->>A: ok — PAY-…
    A->>U: That's done. 128.50
    Note over A,E: graded: db 1 · comm 1 · policy 1 → reward 1
```

**The harness owns the loop, not the agent.** The agent is asked for one action
at a time; the harness applies it, records it, counts it against the step cap
and the cost cap, and decides when the run is over. That is what lets a scripted
stub and a model-backed agent sit behind one interface, and it is what makes a
sweep resumable.

> **The agent today is scripted, and it is not pretending otherwise.** It
> derives a correct plan from the annotated goal state — which no real agent can
> see — then deviates at configured rates. It exists so the whole pipeline can
> be built and tested at zero cost. Every number in this tutorial describes
> the pipeline, not an agent's ability.

---

## 6. A sweep that survives being killed

```mermaid
stateDiagram-v2
    [*] --> pending: work enumerated<br/>(task × trial)
    pending --> running: claim_run<br/>(partial steps cleared)
    running --> completed: save_run<br/>(one transaction)
    running --> pending: recover()<br/>after kill -9
    completed --> [*]: skipped on resume
```

Three things make it work:

1. **Deterministic ids.** `run_id = sweep:task:trial`, and the sweep id is a
   hash of agent, config, suite, trials and seed. The same work always lands on
   the same primary key, so a retry overwrites instead of appending.
2. **One transaction per run.** Run row, steps and log commit together, on a
   WAL database with full sync.
3. **Recovery on open.** Anything left `running` by a killed process is reset to
   `pending` and its partial steps deleted.

Prove it yourself:

```bash
make run                          # 3 agents × 93 tasks × 5 trials = 1,395 runs
PYTHONPATH=src python -m arlab run --agent stub-careful --trials 5
```

> The second command prints `executed 0  skipped 465`. Nothing was redone and
> nothing was counted twice.

Ctrl-C is the easy case. The real test is `kill -9`, which gives the process no
chance to tidy up:

```bash
PYTHONPATH=src python -m arlab --db runs/kill.sqlite3 run --agent stub-stubborn --trials 5 &
sleep 0.5 && kill -9 $!                       # no cleanup, no final write
PYTHONPATH=src python -m arlab --db runs/kill.sqlite3 run --agent stub-stubborn --trials 5
```

> Run on 2026-12-26: the kill left **86 completed and 1 half-written**. The
> resume recovered the interrupted run, reported `executed 379  skipped 86`,
> and finished with **465 runs, 465 unique ids, none with missing steps**.

---

## 7. Why `pass^k`, and not accuracy

![pass^k decays with k](tutorial/diagrams/reliability-decay.svg)

`pass^k` is the chance that **all k trials** of a task succeed, averaged over
tasks — τ-bench's metric, `C(c,k) / C(n,k)`.

The careful agent scores **0.903 once** and **0.624 five times running**. Same
agent, same tasks. The gap between those two numbers is the entire reason this
project exists.

**The bands matter as much as the lines.** They are bootstrapped over *tasks*,
not runs, because five trials of one task are not five independent samples.
Resampling runs instead would have made them about half as wide and the
comparisons below would have started finding differences that are not there.

```bash
make metrics
```

> Three `pass^k` tables with 95% CIs, then the paired comparisons. Watch the
> wording: a difference whose interval contains zero is printed as
> *"indistinguishable"*, never as a winner.

---

## 8. How runs actually fail

![failure modes by agent](tutorial/diagrams/failure-distribution.svg)

The labels were candidates first and survived only because real runs produced
them. The number that keeps this honest is the **unclassified rate** — failing
runs no label fitted. Over 1,395 runs and 294 failures it is **0**.

Two labels are declared and never fired, and are reported as zero rather than
quietly dropped:

| Label | Why it never fires |
|---|---|
| `wrong_tool` | The scripted agent always picks the right tool. A real model will not. |
| `step_cap_exhausted` | Not at the default cap of 30. Run `--step-cap 8` and it appears 26 times. |

```bash
make taxonomy
PYTHONPATH=src python -m arlab --db runs/cap.sqlite3 run --agent stub-stubborn --trials 3 --step-cap 8 --quiet
PYTHONPATH=src python -m arlab --db runs/cap.sqlite3 taxonomy | grep step_cap
```

---

## 9. The handoff gate

The centrepiece. Watch the first `k` steps, predict P(fail), and hand the task
to a human before the attempt is wasted.

```mermaid
flowchart LR
    S["first k steps"] --> F["features<br/>failed calls · retries<br/>tool entropy · authenticated?<br/>elapsed · stated confidence"]
    F --> L["ridge logistic regression"]
    L --> P["P(fail)"]
    P --> D{"≥ threshold?"}
    D -- yes --> H["hand to a human"]
    D -- no --> C["let it run"]
```

![what a handoff buys](tutorial/diagrams/gate-tradeoff.svg)

**The dashed line is the only baseline that matters.** Handing off a random
fraction *f* of attempts costs *f* interventions and catches *f* of the
failures, so random handoff is exactly the identity line. A gate earns its
place only above it.

Two protocol decisions that are easy to get wrong, and would both have inflated
these numbers:

- **Grouped folds.** Every score is out of fold with *whole tasks* held out. A
  random split would let the model recognise a task it had already seen.
- **The outcome is never a feature.** No reward, no label, no step after `k`.

### The honest finding

| agent | k | trace features only | + task metadata |
|---|---|---|---|
| stub-hasty | 5 | **0.835** | 0.865 |
| stub-stubborn | 5 | 0.687 | 0.775 |
| stub-careful | 3 | **0.481** | 0.698 |

For the careful agent, trajectory features score **below chance**. Its failures
are `hallucinated_confirmation` and `premature_stop` — things that happen at the
*end* of a run — so the first three steps say nothing about them. The column
that looks respectable is the one with task metadata, and all it has learned is
*which tasks are hard*, not that this run is going wrong.

> **The gate works when the failure mode is early and visible, and does not work
> when the failure is at the end.** That is the result. A clean negative with a
> sound method is still a result.

```bash
make gate
PYTHONPATH=src python -m arlab gate --k 5 --no-task-features
```

> `lab gate` prints *"does not separate failures from successes"* whenever
> AUC ≤ 0.55, so a weak gate cannot be mistaken for a strong one at a glance.

---

## 10. The export

One JSON document, written atomically, documented in [`SCHEMA.md`](SCHEMA.md).

```mermaid
flowchart LR
    subgraph DOC["exports/latest.json — schema 1.0.0"]
        direction TB
        H["export{} — source, is_real_data, counts"]
        D["domain{} — tools, policy rules"]
        T["tasks[]"]
        S["sweeps[]"]
        R["runs[] → steps[]"]
        M["metrics{} — by_agent, comparisons,<br/>failure_distribution, gate_curve"]
    end
    DOC --> UI["the visual console<br/>reads this, and only this"]
```

```bash
make export                                             # exports/latest.json, with steps
PYTHONPATH=src python -m arlab export --no-steps --out exports/index.json
make sample                                             # the synthetic reference document
```

| File | Size | Use |
|---|---|---|
| `exports/latest.json` | 7.6 MB | Everything, steps included |
| `exports/index.json` | 3.3 MB | Same runs without step arrays |
| `exports/sample/sample-export.json` | 142 KB | Synthetic; every field and every label populated |

> `export.is_real_data` is `false` in the sample. Anything reading an export
> should check that flag before drawing a number.

---

## Where to look next

| If you want to… | Read |
|---|---|
| change the world | `src/arlab/domain/` — `seed.py`, `tools.py`, `policy.md` |
| add tasks | `src/arlab/tasks/suite.py`; the oracle test will tell you if they are solvable |
| add a model-backed agent | `src/arlab/agents/base.py` — one method, `act(ctx) -> Action` |
| check the maths | `tests/test_metrics.py` — `pass^k` against values computed by hand |
| change the export | `SCHEMA.md` first, then `src/arlab/export/trace.py` |

### Keeping this file true

It is updated at the end of each working session, and the three figures are
regenerated from the export, never drawn by hand:

```bash
make export && PYTHONPATH=src python scripts/make_figures.py
```

`scripts/make_figures.py` refuses to draw from a synthetic export, so a figure
cannot quietly end up showing made-up numbers.

---

## Running a sweep against a local model

`lab run --agent ollama:qwen2.5:7b` drives an open-weight model served by
Ollama on this machine. It costs nothing, so there is no `--cost-cap` to set,
but it costs hours: on a 16 GB M3, a 465-run sweep is a few hours of compute.

Two things learned the hard way:

* **A sleeping laptop pauses the sweep.** The first overnight run showed 14
  hours of wall clock and under two hours of compute, because the machine
  idle-slept. Keep it awake, and keep the lid open; a closed lid sleeps
  regardless. Nothing is lost either way, since the sweep resumes, but the
  clock lies to you.
* **Concurrency does not help here.** Measured across 1, 2 and 4 workers:
  34, 37 and 37 tokens a second. One stream already saturates the GPU, so a
  sweep gets faster only by holding shorter conversations, not by running
  more of them at once.

`scripts/local_sweep.sh` sweeps every model in turn, smallest first, so a
complete result exists as early as possible. The results in the README, under
*Three real models*, were run with `STEP_CAP=12`; `scripts/gate_interval.py`
gives each gate score its range.

---

## For a first read: `tutorial/explainer.html`

`TUTORIAL.md` walks through *running* the lab. `tutorial/explainer.html` explains *why it
exists* — the problem, the six pieces, the measured results and what a real sweep would cost —
for someone meeting the project for the first time. Open it in a browser. Every number in it is
read from the real export, including the interactive grid of all 93 tasks.
