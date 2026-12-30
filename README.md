![A cartoon caller, a robot agent and an owl that marks the call, with five lamps for five tries](docs/img/banner.svg)

# Agent Reliability Lab

**Single-run accuracy hides how unreliable an agent is. This measures reliability
properly, classifies how runs fail, and then predicts failure from the first few
steps so the task can be handed to a human before the attempt is wasted.**

### [Open the interactive documentation](https://singhniku.github.io/agent-reliability-lab/)

Animated diagrams, real calls you can replay step by step, and charts you can
operate. The same site is in [`docs/index.html`](docs/index.html) if you would
rather open it from a clone.

| [The idea](https://singhniku.github.io/agent-reliability-lab/#idea) | [Watch a real call](https://singhniku.github.io/agent-reliability-lab/#replay) | [Results](https://singhniku.github.io/agent-reliability-lab/#results) | [Run it](https://singhniku.github.io/agent-reliability-lab/#quickstart) |
|---|---|---|---|

Everything in here is synthetic. The domain, the data, the tasks and the policy
were written for this project.

## What was found

![pass^1, pass^3 and pass^5 for three models, with ranges](docs/img/results.svg)

Three small open-weight models took the same 93 jobs five times each, 1,395 calls
in all. **No model got a single job right all five times.**

---

## The question

An agent that succeeds 90% of the time is not 90% reliable on work you need done
five times running. On the suite below, the careful agent scores
**0.903 on a single run and 0.624 over five** — the same agent, the same tasks.
Report the first number and you have described something that does not exist.

So: measure reliability across repeated trials, find out *how* the failures
happen, and then answer the operational question nobody reports —

> **How much of the agent's success do you keep, per human intervention you spend?**

---

## Architecture

```mermaid
flowchart LR
    subgraph DOM["Acme Utilities (synthetic)"]
        DB[(seeded SQLite-free<br/>in-memory DB)]
        T["12 mock tools<br/>5 read · 7 write"]
        P["policy.md<br/>8 rules, 8 detectors"]
    end

    subgraph HARNESS["Harness"]
        A["Agent<br/>(scripted, or a local<br/>open-weight model)"]
        U["scripted user"]
        R["runner<br/>step cap · cost cap<br/>retry · resume"]
        S[("run store<br/>SQLite, WAL")]
    end

    subgraph OUT["Analysis"]
        G["grader<br/>db × comm × policy"]
        X["taxonomy<br/>11 labels"]
        M["pass^k + CIs<br/>paired bootstrap"]
        GA["handoff gate<br/>first k steps → P(fail)"]
        E["exports/latest.json<br/>schema 1.0.0"]
    end

    DOM --> R
    A <--> R
    U <--> R
    R --> S --> G --> X --> M --> GA --> E
```

Three things the harness is built to survive, because a sweep is meant to run
for hours on a laptop: **`kill -9` at any moment** (runs left mid-flight are
reset and retried, never double-counted), **a flaky provider** (retry with
backoff; a run that still fails escalates rather than vanishing), and **a
runaway bill** (hard dollar cap and step cap enforced by the runner, not
trusted to the agent).

---

## What it measures

### Reliability — `pass^k`, not accuracy

`pass^k` is the chance that **all** `k` trials of a task succeed, averaged over
tasks ([τ-bench, arXiv 2406.12045](https://arxiv.org/abs/2406.12045)):
`pass^k = E_task[ C(c,k) / C(n,k) ]`. Intervals are bootstrapped **over tasks**,
not runs — trials of one task are not independent, and treating 465 runs as 465
independent samples gives intervals that are far too narrow.

93 tasks × 5 trials = 465 runs per agent. 95% CIs, 10,000 resamples:

<details>
<summary><b>Scripted agents: pass^k table (checks the pipeline, not a real agent)</b></summary>

| k | stub-careful | stub-hasty | stub-stubborn |
|---|---|---|---|
| 1 | 0.903 [0.875, 0.929] | 0.630 [0.568, 0.692] | 0.834 [0.794, 0.873] |
| 2 | 0.817 [0.767, 0.867] | 0.452 [0.378, 0.530] | 0.709 [0.645, 0.771] |
| 3 | 0.742 [0.671, 0.810] | 0.352 [0.273, 0.438] | 0.612 [0.530, 0.689] |
| 4 | 0.677 [0.587, 0.761] | 0.292 [0.209, 0.378] | 0.535 [0.443, 0.626] |
| 5 | **0.624** [0.527, 0.720] | **0.258** [0.172, 0.355] | **0.473** [0.376, 0.581] |

</details>

Comparisons use a **paired** bootstrap over the shared tasks, and
**a difference whose interval contains zero is not reported as a result**:

```
stub-careful beats stub-hasty    on pass^1 by 0.273 [+0.222, +0.325]
stub-careful beats stub-stubborn on pass^1 by 0.069 [+0.043, +0.095]
stub-stubborn beats stub-hasty   on pass^3 by 0.260 [+0.195, +0.328]
```

### Failure taxonomy — derived from the traces

Labels were candidates first and kept only when real runs produced them. The
**unclassified rate is reported**, because that number is the honest measure of
whether the taxonomy covers the behaviour. Over 1,395 runs and 294 failures it
is **0**. A run can carry several labels, so shares sum above 1.

<details>
<summary><b>Scripted agents: failure labels table</b></summary>

| | stub-careful (45 fail) | stub-hasty (172 fail) | stub-stubborn (77 fail) |
|---|---|---|---|
| `hallucinated_confirmation` | 48.9% | 58.1% | 57.1% |
| `premature_stop` | 33.3% | 63.9% | 35.1% |
| `unhandled_tool_error` | 22.2% | 56.4% | 32.5% |
| `no_authentication` | 11.1% | 47.1% | 22.1% |
| `policy_violation` | 28.9% | 25.0% | 33.8% |
| `missing_information` | 24.4% | 24.4% | 28.6% |
| `wrong_arguments` | 31.1% | 3.5% | 28.6% |
| `loop` | 22.2% | 1.2% | 29.9% |
| `over_escalation` | 6.7% | 6.4% | 6.5% |

</details>

Two declared labels never fired and are reported as zero rather than dropped:
`wrong_tool` (the scripted agent always picks the right tool) and
`step_cap_exhausted` (it fires at `--step-cap 8`, not at the default 30). All
eight policy rules fired at least once: P2 170, P1 103, P4 13, P6 6, P7 5, P8 3,
P5 2, P3 2.

### The handoff gate — and what it does *not* do

Features from the first `k` steps — failed calls, retries, tool entropy, whether
the customer has been identified, elapsed time, the agent's own stated
confidence — into a ridge logistic regression, scored **out of fold with whole
tasks held out**. A random split would let the model recognise a task it had
already seen; grouped folds are the difference between a real number and a
flattering one.

<details>
<summary><b>Scripted agents: handoff gate table</b></summary>

| agent | k | AUC (trace only) | AUC (+ task metadata) | best operating point |
|---|---|---|---|---|
| stub-hasty | 2 | 0.743 | 0.802 | caught 63% of failures, 0.34 interventions/attempt, kept 83% |
| stub-hasty | 5 | **0.835** | 0.865 | caught 69% of failures, **0.30 interventions/attempt, kept 92%** |
| stub-stubborn | 5 | 0.687 | 0.775 | caught 38% of failures, 0.10 interventions/attempt, kept 95% |
| stub-careful | 3 | **0.481** | 0.698 | — gate reports no separation |

</details>

**The honest finding is the last row.** For the careful agent, trajectory
features at k=3 score *below chance* (AUC 0.481). Its failures are
`hallucinated_confirmation` and `premature_stop` — things that happen at the
*end* of a run — so the first three steps carry no signal about them. The
column that looks better is the one with task metadata, and all that column has
learned is **which tasks are hard**, not that this particular run is going
wrong. Reporting 0.698 as a gate result would be a lie by omission, which is why
both columns are here and why `lab gate` prints
*"does not separate failures from successes"* when AUC ≤ 0.55.

So the gate works when the failure mode is early and visible, and does not work
when the failure is at the end. That is the result.

---

## Three real models

![All 93 jobs for each model. Most squares are dark, meaning never done right](docs/img/jobs.svg)

The same suite, run by three small open-weight models through Ollama on the same
laptop, 26–30 December 2026: 93 tasks × 5 trials = 465 runs each, temperature
0.7, at most 12 agent turns per run, no money spent.

<details>
<summary><b>Scores table</b></summary>

| | Llama 3.2 3B | Qwen 2.5 3B | Qwen 2.5 7B |
|---|---|---|---|
| right, of 465 runs | 21 | 41 | 54 |
| tasks right at least once, of 93 | 16 | 28 | 30 |
| runs cut off at the turn limit | 259 | 383 | 202 |
| pass^1 | 0.045 [0.024, 0.069] | 0.088 [0.058, 0.123] | 0.116 [0.075, 0.161] |
| pass^3 | 0.002 [0.000, 0.005] | 0.005 [0.000, 0.016] | 0.020 [0.005, 0.039] |
| pass^5 | **0.000** | **0.000** | **0.000** |

</details>

**No model got a single task right all five times.** Both Qwen models beat Llama
on pass^1 (the 3B by 0.043 [+0.006, +0.082], the 7B by 0.071 [+0.026, +0.118]).
**The two Qwen models cannot be told apart:** the 7B is ahead on pass^1 by 0.028
[-0.006, +0.065], and that range includes zero.

<details>
<summary><b>By kind of task</b></summary>

| right, by kind of task | Llama 3.2 3B | Qwen 2.5 3B | Qwen 2.5 7B |
|---|---|---|---|
| read | 5 of 85 | 11 of 85 | 17 of 85 |
| write | 1 of 170 | 11 of 170 | 21 of 170 |
| policy trap | 0 of 75 | 15 of 75 | 12 of 75 |
| unanswerable | 7 of 50 | 4 of 50 | 4 of 50 |
| escalate | 8 of 85 | 0 of 85 | 0 of 85 |

</details>

The 85 escalate runs are the ones that should end with a person taking over.
Llama handed over in 10 of them, the 3B Qwen in 5 and the 7B Qwen in 1.

<details>
<summary><b>Failure labels</b></summary>

| share of failed runs | Llama 3.2 3B | Qwen 2.5 3B | Qwen 2.5 7B |
|---|---|---|---|
| `step_cap_exhausted` | 57% | 83% | 46% |
| `unhandled_tool_error` | 75% | 40% | 24% |
| `no_authentication` | 36% | 44% | 9% |
| `policy_violation` | 29% | 26% | 35% |
| `missing_information` | 27% | 25% | 24% |
| `loop` | 26% | 8% | 0% |
| `premature_stop` | 16% | 4% | 17% |
| `wrong_tool` | 2% | 4% | 14% |
| `wrong_arguments` | under 1% | 4% | 7% |
| `hallucinated_confirmation` | under 1% | 3% | 4% |
| `over_escalation` | 2% | under 1% | under 1% |

</details>

A run can carry several labels. No failed run was left without one.

### The handoff gate on real models

![Range of each early warning score against a coin toss](docs/img/warning.svg)

AUC from the steps alone, with the 95% range from resampling whole tasks
(`scripts/gate_interval.py`). 0.5 is chance.

| model | right answers | after 3 steps | after 5 steps |
|---|---|---|---|
| Llama 3.2 3B | 21 | 0.719 [0.569, 0.849] | 0.729 [0.548, 0.860] |
| Qwen 2.5 3B | 41 | 0.513 [0.387, 0.649] | 0.677 [0.570, 0.789] |
| Qwen 2.5 7B | 54 | 0.397 [0.298, 0.506] | 0.523 [0.425, 0.623] |

**From the steps alone, the gate beats chance in three of these six cases, and
never for Qwen 7B.** Even there it is not yet useful as a handoff rule. Between
88% and 95% of runs fail, so catching nearly all the failures means handing over
nearly every run. Adding the kind of task puts every AUC between 0.74 and 0.83,
but that part only says which tasks are hard.

Three things to keep in mind. The turn limit is tight: the 3B Qwen hit it in 82%
of its runs, so its score partly measures the limit. The scripted customer is
sometimes unhelpful, and a more capable model would get past that more often.
And these are three small models at one setting, so they say nothing about larger
ones.

```bash
STEP_CAP=12 ./scripts/local_sweep.sh   # needs Ollama with the three models pulled
PYTHONPATH=src python scripts/gate_interval.py --db runs/local.sqlite3
```

---

## Honest limits

- **All numbers outside the real-model section come from scripted agents.** Each
  derives a correct plan from the annotated goal state — which no real agent can see — and
  deviates at configured rates. They describe **the pipeline**, not any agent's
  ability.
- **The gate's ceiling is set by the stub's design.** Deviations are drawn once
  before the first step; some surface early, some do not. That is deliberate, so
  the gate cannot score 1.0 by construction, but it also means the curve's
  *shape* is a property of this generator.
- **`comm` grading is substring matching** after normalisation, as τ-bench v1
  did. An agent that says "one hundred and twenty-eight dollars fifty" is marked
  wrong. A wrong statement can also pass: in one passing Qwen 7B call the agent
  told the caller the balance was $125 when the account held $231.90, and only
  the monthly figure, 77.30, was checked. A semantic judge is the upgrade and it costs money.
- **The user simulator is scripted**, not a model. A model-simulated user is
  where most of the realism and most of the cost of a benchmark like this lives.
- **The strict `db` grading fails stray writes.** An agent that pays the right
  bill *and* applies an unasked-for credit scores zero. That is intended, and it
  means a more capable agent can fail a task a weaker one passes.

---

## Cost

**Zero so far.** The only model runs so far are local ones through Ollama, which
cost nothing but electricity: about 17 hours of compute for the three. Nothing
will call a paid provider without an
explicit `--cost-cap`, which the runner enforces itself.

A full sweep is **93 tasks × 5 trials = 465 runs**, which the scripted agent
does in **1.4 seconds**. Projected onto published list prices
([platform.claude.com pricing](https://platform.claude.com/docs/en/about-claude/pricing),
read 2026-12-26), from the measured trace shape — 2,567 agent turns, a ~2,000-token
static prefix of policy and tool schemas, context growing ~180 tokens a turn:

<details>
<summary><b>Projected price of one sweep on paid models</b></summary>

| model | no caching | prompt-cached | cached + Batch API |
|---|---|---|---|
| Claude Haiku 5.5 | $0.85 | $0.58 | **$0.29** |
| Claude Sonnet 5.6 | $16.91 | $11.24 | **$5.62** |
| Claude Opus 5.6 | $33.81 | $22.49 | **$11.24** |

</details>

```bash
PYTHONPATH=src python -m arlab cost --agent stub-careful
```

Treat these as a **floor**: a real agent is more verbose and takes more turns
when it gets lost. No paid provider has been chosen.

## Run it

No install needed — every target runs from `src/` via `PYTHONPATH`.

```bash
make check     # ruff + 220 tests
make eval      # whole pipeline on a slice of the suite, under a minute, no model calls
```

```bash
make run       # all three stub profiles, 5 trials each (about 4 seconds)
make metrics   # pass^k curves and paired comparisons
make taxonomy  # observed failure distribution
make gate      # fit and report the handoff gate
make export    # exports/latest.json
make docs      # rebuild the documentation site and the pictures above
```

`pip install -e .` additionally gives you the `lab` command, and
`lab --help` lists everything.

---

## Layout

| Path | What |
|---|---|
| [`docs/`](docs/) | The documentation site. `docs/index.html` opens in any browser |
| [`SCHEMA.md`](SCHEMA.md) | The export a front end reads. Versioned; changes are announced |
| [`TUTORIAL.md`](TUTORIAL.md) | Step-by-step walkthrough with diagrams |
| `src/arlab/domain/` | The database, 12 tools, `policy.md` and its detectors |
| `src/arlab/tasks/` | Task schema and the 93-task suite |
| `src/arlab/harness/` | Store, runner, grader, user simulator |
| `src/arlab/metrics/` | `pass^k`, `pass@k`, cluster and paired bootstrap |
| `src/arlab/taxonomy/` | Failure classification |
| `src/arlab/gate/` | Features and the handoff classifier |
| `exports/sample/` | Synthetic export exercising every field |

**The suite's own acceptance test** is that a perfect oracle solves all 93 tasks
(`tests/test_harness.py::TestSuite`). It found five real bugs the first time it
ran, and a task that cannot be passed never reaches a sweep.

## Licence

MIT. Built on a 16 GB M3 MacBook; no GPU, no CUDA, one dependency (`numpy`).
