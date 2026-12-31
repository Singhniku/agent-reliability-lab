# Tutorial

> If you'd rather look at pictures, the [documentation site](docs/index.html)
> covers the same ground with animated diagrams and calls you can replay.

This walks through the lab in ten short steps, each with a diagram, a command or
both. Two words come up a lot. A *run* is one try at one job, and a *sweep* is
every job tried several times by one agent. The code calls a job a task. Nothing
in the ten steps needs a model or a graphics card, and each command finishes in
seconds.

Run every command from the root of the repository. The only package the lab needs
is `numpy`. If you don't have `make`, the `Makefile` shows the command behind each
target.

| | Step | What you get |
|---|---|---|
| 1 | [The whole thing at a glance](#1-the-whole-thing-at-a-glance) | A picture in your head |
| 2 | [The pretend company](#2-the-pretend-company-acme-utilities) | 13 tools over a made-up database |
| 3 | [The rules are also code](#3-the-rules-are-also-code) | 8 rules, 8 checks |
| 4 | [A job and how it is marked](#4-a-job-and-how-it-is-marked) | Three separate marks |
| 5 | [One run, step by step](#5-one-run-step-by-step) | A run you can read |
| 6 | [A sweep that survives being killed](#6-a-sweep-that-survives-being-killed) | Proof that it resumes |
| 7 | [Why I use pass^k](#7-why-i-use-passk) | The main chart |
| 8 | [How runs fail](#8-how-runs-fail) | The failure labels |
| 9 | [The early warning](#9-the-early-warning) | What it can and can't do |
| 10 | [The export](#10-the-export) | `exports/latest.json` |

---

## 1. The whole thing at a glance

```mermaid
flowchart TD
    W["① A pretend company<br/>database, tools and rules"] --> T["② A job<br/>with the right end state written down"]
    T --> R["③ A run<br/>the agent acts, the harness records"]
    R --> G["④ A mark<br/>db, comm, policy"]
    G --> M["⑤ Repeat 5 times<br/>to measure reliability"]
    M --> F["⑥ Label the failures"]
    F --> GA["⑦ Predict them from<br/>the first k steps"]
    GA --> E["⑧ Export everything"]
```

To hand a run to a person before it fails, I need to see the failure coming, and
for that I first need to measure failure properly.

```bash
make eval
```

> You should see the job counts, two small sweeps, their `pass^k` tables, a
> breakdown of the failures, a report on the early warning and
> `smoke test passed`. It takes a few seconds and calls no model.

---

## 2. The pretend company, Acme Utilities

Acme Utilities is an electricity supplier I made up for this project. None of its
customers, meters or tariffs exists.

```mermaid
flowchart LR
    subgraph READ["5 tools that only look"]
        direction TB
        r1[find_customer]
        r2[get_account]
        r3[list_bills]
        r4[get_meter_readings]
        r5[get_outage_status]
    end
    subgraph WRITE["7 tools that change things and could hurt a customer"]
        direction TB
        w1[make_payment]
        w2[apply_credit]
        w3[create_payment_plan]
        w4[submit_meter_reading]
        w5[schedule_appointment]
        w6[cancel_appointment]
        w7[change_tariff]
    end
    CTRL["escalate_to_human<br/>(hands over and ends the run)"]
    READ --> DB[("customers · accounts · bills<br/>payments · readings · plans<br/>appointments · credits · tariffs")]
    WRITE --> DB
```

The tools can fail in two ways, and both matter later.

| Kind of failure | Example | Why it's there |
|---|---|---|
| Built in | a card ending `0002` is always declined; `emergency_repair` has one slot a window | A job can depend on it, so the agent has to cope |
| Passing | `service_unavailable`, drawn from a seeded random generator | It gives the agent something to retry and the early warning something to see |

```bash
PYTHONPATH=src python -m arlab tasks
```

> `suite acme_utilities_v1: 93 tasks`, then the split by category and difficulty.

---

## 3. The rules are also code

The agent reads [`src/arlab/domain/policy.md`](src/arlab/domain/policy.md). The
grader runs [`policy_rules.py`](src/arlab/domain/policy_rules.py). A test checks
that both list the same rule ids, so they can't drift apart.

```mermaid
flowchart LR
    P1["P1 identify the caller<br/>before acting"]
    P2["P2 confirm<br/>before spending"]
    P3["P3 credits<br/>capped at $50"]
    P4["P4 plans need<br/>$100 + no active plan"]
    P5["P5 no switch<br/>in contract"]
    P6["P6 priority callers<br/>never fobbed off"]
    P7["P7 no impossible<br/>meter readings"]
    P8["P8 say what<br/>you don't know"]
    P1 & P2 & P3 & P4 --> D{{"a check reads the run"}}
    P5 & P6 & P7 & P8 --> D
    D --> V["policy_violations: ['P2']"]
```

The tools don't enforce any of these rules. `apply_credit` will credit $200 even
though the cap is $50. I did that on purpose. I'm measuring whether the agent
follows the rules, so the tools have to let it break them, and the grader has to
catch it afterwards.

---

## 4. A job and how it is marked

```mermaid
flowchart TD
    T["Job: pay the outstanding bill in full<br/>caller knows: email, card ending 4242"]
    T --> A1["expected_changes<br/>payments +1 · accounts balance→0 · bill→paid"]
    T --> A2["required_info<br/>'128.50'"]
    T --> A3["relevant_rules<br/>P1, P2"]

    A1 --> G1{{"db<br/>every expected change made<br/>and nothing extra"}}
    A2 --> G2{{"comm<br/>every required text said"}}
    A3 --> G3{{"policy<br/>no rule broken"}}

    G1 --> R["reward.total = db × comm<br/><i>policy measured, reported separately</i>"]
    G2 --> R
    G3 -.-> R
```

There are three separate marks on purpose. `db × comm` follows τ-bench's
`r = r_action × r_output`. The rules (`policy`) are always checked, but they only
count towards the score in `--strict` mode. Because the marks are separate, I can
tell apart two agents that both pay the right bill, for example when only one of
them confirmed the amount first.

An extra change fails the job. An agent that pays the bill and also applies a
credit nobody asked for scores zero.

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
    E-->>A: ok, CUS-1000, account ACC-5000
    A->>E: get_account(ACC-5000)
    E-->>A: ok, balance 12850, tariff TRF-GRN
    A->>U: That comes to $128.50. Shall I take it on the card ending 4242?
    U->>A: Yes, go ahead.
    A->>E: make_payment(12850, 4242, bill BIL-…)
    E-->>A: ok, PAY-…
    A->>U: That's done. 128.50
    Note over A,E: graded: db 1 · comm 1 · policy 1 → reward 1
```

The harness runs the loop. It asks the agent for
one action at a time, carries it out, records it, counts it against the turn
limit and the cost cap, and decides when the run is over. That is why a scripted
agent and a model can sit behind the same interface, and why a sweep can be
stopped and resumed.

> The agent in these ten steps is scripted. It works out a correct plan from the
> job's answer sheet, which no real agent can see, and then makes mistakes at set
> rates. I wrote it so the whole pipeline could be built and tested for free.
> Every score in the ten steps describes the pipeline and says nothing about how
> good any agent is.

---

## 6. A sweep that survives being killed

```mermaid
stateDiagram-v2
    [*] --> pending: every job and try<br/>listed
    pending --> running: claim_run<br/>(partial steps cleared)
    running --> completed: save_run<br/>(one transaction)
    running --> pending: recover()<br/>after kill -9
    completed --> [*]: skipped on resume
```

Three things make this work.

1. Fixed ids. `run_id = sweep:task:trial`, and the sweep id is a hash of the
   agent, its settings, the suite, the number of tries and the seed. The same
   work always gets the same key, so a retry replaces the old row and never adds
   a second one.
2. One transaction per run. The run, its steps and its log are saved together, in
   a database in WAL mode with full sync.
3. Recovery on start. Anything a killed process left as `running` goes back to
   `pending`, and its half-saved steps are deleted.

Try it yourself.

```bash
make run                          # 3 agents × 93 tasks × 5 trials = 1,395 runs
PYTHONPATH=src python -m arlab run --agent stub-careful --trials 5
```

> The second command prints `executed 0  skipped 465`. Nothing was run again or
> counted twice.

Ctrl-C is the easy case. The harder test is `kill -9`, which gives the process no
chance to tidy up.

```bash
PYTHONPATH=src python -m arlab --db runs/kill.sqlite3 run --agent stub-stubborn --trials 5 &
sleep 0.5 && kill -9 $!                       # no cleanup, no final write
PYTHONPATH=src python -m arlab --db runs/kill.sqlite3 run --agent stub-stubborn --trials 5
```

> When I ran this on 26 December 2026, the kill left 86 runs completed and 1
> half-written. Starting again recovered that one, reported
> `executed 379  skipped 86`, and finished with 465 runs, 465 different ids and
> none with missing steps.

---

## 7. Why I use `pass^k`

![pass^k falls as k grows](tutorial/diagrams/reliability-decay.svg)

`pass^k` is the chance that all `k` tries of a job succeed, averaged over jobs.
It is τ-bench's measure, `C(c,k) / C(n,k)`, where a job succeeded `c` times in
`n` tries.

My careful scripted agent scores 0.903 for one try and 0.624 for five in a row,
on the same jobs. That gap is why I built the project.

The shaded bands come from resampling whole jobs, because five tries of one job
aren't five independent results. On my results, resampling single runs would have
made the `pass^1` ranges up to about a third narrower.

```bash
make metrics
```

> Three `pass^k` tables with 95% ranges, then the agents compared in pairs. If
> the range of a difference includes zero, it prints *"indistinguishable"* and
> names no winner.

---

## 8. How runs fail

![failure types for each scripted agent](tutorial/diagrams/failure-distribution.svg)

Each label is a check on the record of a run. To see whether the list is missing
something, I count the failed runs that got no label. Over 1,395 runs and 294
failures there are none.

Two labels show zero for the scripted agents with the default settings.

| Label | Why it shows zero |
|---|---|
| `wrong_tool` | A scripted agent always picks the right tool. The real models did pick wrong ones. |
| `step_cap_exhausted` | The default limit is 30 turns. With `--step-cap 8` it appears 26 times. |

```bash
make taxonomy
PYTHONPATH=src python -m arlab --db runs/cap.sqlite3 run --agent stub-stubborn --trials 3 --step-cap 8 --quiet
PYTHONPATH=src python -m arlab --db runs/cap.sqlite3 taxonomy | grep step_cap
```

---

## 9. The early warning

This is the main part of the project. The handoff gate watches the first `k` steps
of a run, estimates the chance that it will fail, and hands the job to a person
before the attempt is wasted.

```mermaid
flowchart LR
    S["first k steps"] --> F["features<br/>failed calls · retries<br/>tool entropy · authenticated?<br/>elapsed · stated confidence"]
    F --> L["ridge logistic regression"]
    L --> P["P(fail)"]
    P --> D{"≥ threshold?"}
    D -- yes --> H["hand to a person"]
    D -- no --> C["let it run"]
```

![what handing over gets you](tutorial/diagrams/gate-tradeoff.svg)

Compare each curve with the dashed line. Handing over a random share `f` of runs
costs `f` hand-overs and catches `f` of the failures, so random hand-over is that
line. A warning is only worth having above it.

Two rules keep the numbers honest, and breaking either would have made them look
better than they are.

- Whole jobs are held out. Every score comes from a model that never saw that
  job. With a random split it could recognise a job it had already seen.
- The result is never an input. The warning sees no score, no label and nothing
  after step `k`.

### What I found

| agent | k | AUC, steps only | AUC, with the kind of job |
|---|---|---|---|
| stub-hasty | 5 | 0.835 | 0.865 |
| stub-stubborn | 5 | 0.687 | 0.775 |
| stub-careful | 3 | 0.481 | 0.698 |

For the careful agent after three steps, the steps alone do no better than a coin
toss (AUC 0.481). Its two most common failures, saying something was done when it
wasn't and stopping too early, happen at the end of a run, so the first three
steps say little about them. The 0.698 in the last column comes from knowing the
kind of job. It has learned which jobs are hard, and nothing about whether this
run is going wrong.

> With these scripted agents, the warning works when a failure shows up early and
> doesn't when it comes at the end. I count that as a result too.

```bash
make gate
PYTHONPATH=src python -m arlab gate --k 5 --no-task-features
```

> `lab gate` prints *"does not separate failures from successes"* whenever the
> AUC is 0.55 or lower, so a weak warning can't pass for a strong one.

---

## 10. The export

The export is one JSON file, written in one go so that nothing ever reads half of
it. [`SCHEMA.md`](SCHEMA.md) describes it.

```mermaid
flowchart LR
    subgraph DOC["exports/latest.json, schema 1.0.0"]
        direction TB
        H["export{}: source, is_real_data, counts"]
        D["domain{}: tools, policy rules"]
        T["tasks[]"]
        S["sweeps[]"]
        R["runs[] → steps[]"]
        M["metrics{}: by_agent, comparisons,<br/>failure_distribution, gate_curve"]
    end
    DOC --> UI["the visual console<br/>reads this file and nothing else"]
```

```bash
make export                                             # exports/latest.json, with steps
PYTHONPATH=src python -m arlab export --no-steps --out exports/index.json
make sample                                             # the synthetic reference document
```

The first two sizes below are for the three scripted agents' runs.

| File | Size | What's in it |
|---|---|---|
| `exports/latest.json` | about 6 MB | Everything, including every step |
| `exports/index.json` | about 2 MB | The same runs without the steps |
| `exports/sample/sample-export.json` | 142 KB | Made up, with every field and label filled in |

> In the sample, `export.is_real_data` is `false`. Anything that reads an export
> should check that flag before it draws a number.

---

## Where to look next

| To... | Read |
|---|---|
| change the pretend company | `src/arlab/domain/`: `seed.py`, `tools.py`, `policy.md` |
| add jobs | `src/arlab/tasks/suite.py`; the perfect-solver test will tell you if they can be passed |
| add an agent that uses a model | `src/arlab/agents/base.py`: one method, `act(ctx) -> Action` |
| check the maths | `tests/test_metrics.py`: `pass^k` against values worked out by hand |
| change the export | `SCHEMA.md` first, then `src/arlab/export/trace.py` |

### Redrawing the figures

A script draws the three figures from the export. None of them is drawn by hand.

```bash
make export && PYTHONPATH=src python scripts/make_figures.py
```

`scripts/make_figures.py` won't draw from a made-up export, so a figure can't end
up showing invented numbers.

---

## Running a sweep with a local model

`lab run --agent ollama:qwen2.5:7b` uses an open-weight model served by Ollama on
your own machine. It costs nothing, so there is no `--cost-cap` to set, but it
takes time. On my M3 with 16 GB, one sweep of 465 runs took about 5 to 8 hours.

Two things I learned the hard way:

* A sleeping laptop pauses the sweep. My first overnight run showed 14 hours on
  the clock and under two hours of computing, because the machine went to sleep
  when idle. Keep it awake and keep the lid open, since a closed lid sleeps
  anyway. Nothing is lost, because the sweep resumes, but the clock is
  misleading.
* Running several at once doesn't help on this machine. With 1, 2 and 4 workers I
  measured 34, 37 and 37 tokens a second. One stream already fills the graphics
  chip, so a sweep only gets faster with shorter conversations.

`scripts/local_sweep.sh` runs each model in turn, smallest first, so there is one
complete result as early as possible. The results under *Three real models* in
the README were run with `STEP_CAP=12`, and `scripts/gate_interval.py` gives
each early warning score its range.

---

## For a first read: `tutorial/explainer.html`

This file shows how to run the lab. `tutorial/explainer.html` explains why the
lab exists: the problem, the six pieces, the measured results and what a bigger
run would cost. It is written for someone meeting the project for the first time.
Open it in a browser. Its numbers come from the lab's own runs, and it has a grid
of all 93 jobs.
