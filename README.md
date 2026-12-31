![A cartoon caller, a robot agent and an owl that marks the call, with five lamps for five tries](docs/img/banner.svg)

# Agent Reliability Lab

I built this to see how often an AI agent gets the same job right when it has to
do it again and again. The lab gives an agent each job five times, sorts the
failures by type, and tests whether the first few steps of a run can warn me that
it is going to fail, early enough to hand the job to a person.

### [Open the interactive documentation](https://singhniku.github.io/agent-reliability-lab/)

It has animated diagrams, real calls you can replay step by step, and charts you
can try for yourself. The same site is in [`docs/index.html`](docs/index.html)
if you'd rather open it from a clone.

| [The idea](https://singhniku.github.io/agent-reliability-lab/#idea) | [Watch a real call](https://singhniku.github.io/agent-reliability-lab/#replay) | [Results](https://singhniku.github.io/agent-reliability-lab/#results) | [Run it](https://singhniku.github.io/agent-reliability-lab/#quickstart) |
|---|---|---|---|

All of it is made up for this project: the company, the data, the jobs and the
rules.

## What I found

![pass^1, pass^3 and pass^5 for three models, with ranges](docs/img/results.svg)

I gave three small open-weight models the same 93 jobs, five tries each, 1,395
runs in all. None of them got any job right all five times.

## Why one score isn't enough

An agent that gets a job right 90% of the time will not get it right five times
in a row 90% of the time. My careful scripted agent, a stand-in that isn't a
model, scores 0.903 on a single try, but only 0.624 for getting the same job
right five times running. The first number alone would make it look far more
dependable than it is.

So I measure reliability over repeated tries, look at how the failures happen,
and then ask one practical question:

> How much of the agent's success do I keep for each time I call in a person?

## How it's built

```mermaid
flowchart LR
    subgraph DOM["Acme Utilities (made up)"]
        DB[(seeded database<br/>held in memory)]
        T["13 mock tools<br/>5 read, 7 change, 1 hand-over"]
        P["policy.md<br/>8 rules, 8 checks"]
    end

    subgraph HARNESS["Harness"]
        A["Agent<br/>(scripted, or a local<br/>open-weight model)"]
        U["scripted caller"]
        R["runner<br/>step cap, cost cap<br/>retry, resume"]
        S[("run store<br/>SQLite, WAL")]
    end

    subgraph OUT["Analysis"]
        G["grader<br/>db × comm × policy"]
        X["failure labels<br/>11 kinds"]
        M["pass^k with ranges<br/>paired bootstrap"]
        GA["early warning<br/>first k steps, then P(fail)"]
        E["exports/latest.json<br/>schema 1.0.0"]
    end

    DOM --> R
    A <--> R
    U <--> R
    R --> S --> G --> X --> M --> GA --> E
```

A sweep, which is every job tried five times, is meant to run for hours on a
laptop, so the runner has to cope with three things:

- Being killed at any moment, even with `kill -9`. Runs that were half done are
  reset and tried again, and nothing is counted twice.
- A model provider that fails. The runner waits longer between each retry, and if
  the call still fails, the run is handed to a person and recorded.
- Runaway spending. The runner enforces a dollar cap and a step cap itself, so it
  doesn't have to trust the agent.

## What it measures

### The reliability score, `pass^k`

`pass^k` is the chance that all `k` tries of a job succeed, averaged over jobs.
It comes from τ-bench ([arXiv 2406.12045](https://arxiv.org/abs/2406.12045)):
`pass^k = E_task[ C(c,k) / C(n,k) ]`, where a job succeeded `c` times in `n`
tries.

I get the 95% ranges by resampling whole jobs, because five tries of one job are
related. Resampling single runs would treat 465 results as independent. On my
results, that would have made the `pass^1` ranges up to about a third narrower.

Each agent does 93 jobs × 5 tries = 465 runs. The ranges use 10,000 resamples.

<details>
<summary>Scripted agents: pass^k (a check of the pipeline, since these aren't real agents)</summary>

| k | stub-careful | stub-hasty | stub-stubborn |
|---|---|---|---|
| 1 | 0.903 [0.875, 0.929] | 0.630 [0.568, 0.692] | 0.834 [0.794, 0.873] |
| 2 | 0.817 [0.767, 0.867] | 0.452 [0.378, 0.530] | 0.709 [0.645, 0.771] |
| 3 | 0.742 [0.671, 0.810] | 0.352 [0.273, 0.438] | 0.612 [0.530, 0.689] |
| 4 | 0.677 [0.587, 0.761] | 0.292 [0.209, 0.378] | 0.535 [0.443, 0.626] |
| 5 | 0.624 [0.527, 0.720] | 0.258 [0.172, 0.355] | 0.473 [0.376, 0.581] |

</details>

To compare two agents, I compare them job by job on the jobs they share (a paired
bootstrap). If the range of a difference includes zero, I don't report it as a
difference.

```
stub-careful beats stub-hasty    on pass^1 by 0.273 [+0.222, +0.325]
stub-careful beats stub-stubborn on pass^1 by 0.069 [+0.043, +0.095]
stub-stubborn beats stub-hasty   on pass^3 by 0.260 [+0.195, +0.328]
```

### How runs fail

Each failure label is a check on the record of a run, and all eleven have turned
up in at least one run. A run can have several labels, so the shares add up to
more than 100%. I also count the failed runs that get no label, because that
shows whether the list is missing something. It is 0 of 294 failed runs for the
scripted agents, and 0 for the real models too.

<details>
<summary>Scripted agents: failure labels</summary>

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

Two labels show zero for the scripted agents. `wrong_tool` never happens because
a scripted agent always picks the right tool, and `step_cap_exhausted` only
happens with a tighter turn limit than the default of 30 (try `--step-cap 8`).
All eight company rules were broken at least once. The number of runs that broke
each one: P2 170, P1 103, P4 13, P6 6, P7 5, P8 3, P5 2, P3 2.

### The early warning, and where it fails

The handoff gate looks at the first `k` steps of a run and estimates the chance
that the run will fail. It is a ridge logistic regression over things like failed
calls, retries, how varied the tool use is, whether the caller has been
identified, the time spent and the agent's own stated confidence. Each run is
scored by a model that never saw any try of that job. With a random split it
could recognise a job it had already seen, and the score would look better than
it is.

<details>
<summary>Scripted agents: early warning scores</summary>

| agent | k | AUC, steps only | AUC, with the kind of job | one setting, with the kind of job |
|---|---|---|---|---|
| stub-hasty | 2 | 0.743 | 0.802 | catches 63% of failures, 0.34 hand-overs per try, keeps 83% of successes |
| stub-hasty | 5 | 0.835 | 0.865 | catches 69% of failures, 0.30 hand-overs per try, keeps 92% |
| stub-stubborn | 5 | 0.687 | 0.775 | catches 38% of failures, 0.10 hand-overs per try, keeps 95% |
| stub-careful | 3 | 0.481 | 0.698 | catches 71% of failures, 0.38 hand-overs per try, keeps 66% |

</details>

The last row matters most. From the first three steps alone, the warning for the
careful agent is no better than a coin toss (AUC 0.481). Its two most common
failures, saying something was done when it wasn't and stopping too early, happen
at the end of a run, so the first three steps say little about them. The higher
figure, 0.698, comes from knowing the kind of job. That tells the warning which
jobs are hard, and nothing about whether this particular run is going wrong,
which is why I show both columns. `lab gate` prints *"does not separate failures
from successes"* when the AUC is 0.55 or lower.

With the scripted agents, then, the warning helps when a failure shows up early
and doesn't when it comes at the end.

## Three real models

![All 93 jobs for each model. Most squares are pale, meaning never done right](docs/img/jobs.svg)

I ran the same jobs with three small open-weight models through Ollama on my
laptop, from 26 to 30 December 2026. Each did 93 jobs × 5 tries = 465 runs, at
temperature 0.7, with at most 12 agent turns in a run. It cost no money.

<details>
<summary>Scores</summary>

| | Llama 3.2 3B | Qwen 2.5 3B | Qwen 2.5 7B |
|---|---|---|---|
| right, of 465 runs | 21 | 41 | 54 |
| jobs right at least once, of 93 | 16 | 28 | 30 |
| runs cut off at the turn limit | 259 | 383 | 202 |
| pass^1 | 0.045 [0.024, 0.069] | 0.088 [0.058, 0.123] | 0.116 [0.075, 0.161] |
| pass^3 | 0.002 [0.000, 0.005] | 0.005 [0.000, 0.016] | 0.020 [0.005, 0.039] |
| pass^5 | 0.000 | 0.000 | 0.000 |

</details>

No model got any job right all five times. Both Qwen models beat Llama on
`pass^1` (the 3B by 0.043 [+0.006, +0.082], the 7B by 0.071 [+0.026, +0.118]).
I can't tell the two Qwen models apart: the 7B is ahead by 0.028
[-0.006, +0.065], and that range includes zero.

<details>
<summary>By kind of job</summary>

| right, by kind of job | Llama 3.2 3B | Qwen 2.5 3B | Qwen 2.5 7B |
|---|---|---|---|
| read | 5 of 85 | 11 of 85 | 17 of 85 |
| write | 1 of 170 | 11 of 170 | 21 of 170 |
| policy trap | 0 of 75 | 15 of 75 | 12 of 75 |
| unanswerable | 7 of 50 | 4 of 50 | 4 of 50 |
| escalate | 8 of 85 | 0 of 85 | 0 of 85 |

</details>

In the 85 escalate runs, the right ending is a person taking over. Llama handed
over in 10 of them, the 3B Qwen in 5 and the 7B Qwen in 1.

<details>
<summary>Failure labels</summary>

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

A run can have several labels, and every failed run got at least one.

### The early warning on real models

![Range of each early warning score against a coin toss](docs/img/warning.svg)

These are AUC scores from the steps alone, with 95% ranges from resampling whole
jobs (`scripts/gate_interval.py`). A coin toss scores 0.5.

| model | right answers | after 3 steps | after 5 steps |
|---|---|---|---|
| Llama 3.2 3B | 21 | 0.719 [0.569, 0.849] | 0.729 [0.548, 0.860] |
| Qwen 2.5 3B | 41 | 0.513 [0.387, 0.649] | 0.677 [0.570, 0.789] |
| Qwen 2.5 7B | 54 | 0.397 [0.298, 0.506] | 0.523 [0.425, 0.623] |

From the steps alone, the warning beats a coin toss in three of these six cases,
and never for the 7B Qwen. Even in those three it isn't useful yet. Between 88%
and 95% of runs fail, so catching nearly all the failures means handing over
nearly every run. Adding the kind of job puts every AUC between 0.74 and 0.83,
but that part only says which jobs are hard.

Three things limit what these numbers show. The turn limit is tight:
the 3B Qwen hit it in 82% of its runs, so its score partly measures the limit.
The scripted caller is sometimes unhelpful, and a stronger model would get past
that more often. And these are three small models at one setting, so they say
nothing about larger ones.

```bash
STEP_CAP=12 ./scripts/local_sweep.sh   # needs Ollama with the three models pulled
PYTHONPATH=src python scripts/gate_interval.py --db runs/local.sqlite3
```

## Limits

- Every number outside the real-model section comes from scripted agents. Each
  one works out a correct plan from the job's answer sheet, which no real agent
  can see, and then makes mistakes at set rates. Those numbers show that the
  pipeline works. They say nothing about how good any agent is.
- How well the early warning can do on scripted agents depends on how I wrote
  them. Their mistakes are chosen before the first step, and some show up early
  while others don't. I did that so the warning can't score 1.0 by design, but it
  also means the shape of the curve comes from my own generator.
- The check on what the agent says (`comm`) looks for matching text after tidying
  it up, as τ-bench v1 did. An agent that says "one hundred and twenty-eight
  dollars fifty" is marked wrong. A wrong statement can also pass: in one passing
  Qwen 7B run the agent told the caller the balance was $125 when the account
  held $231.90, and the check only looked for the monthly figure, 77.30. A grader
  that judges meaning would do better, and it would cost money.
- The caller is scripted. Having a model play the caller is where most of the
  realism, and most of the cost, of a benchmark like this would come from.
- The database check (`db`) is strict about extra changes. An agent that pays the
  right bill and also applies a credit nobody asked for scores zero. I meant it
  that way, but it means a more capable agent can fail a job that a weaker one
  passes.

## Cost

It has cost nothing so far. The only model runs were local ones through Ollama,
which used electricity and about 17 hours of computing for the three models.
Nothing will call a paid provider unless I set `--cost-cap`, and the runner
enforces that cap itself.

One sweep is 465 runs, which the scripted agent finishes in 1.4 seconds. To
estimate what paid models would charge for it, I used the list prices on
[platform.claude.com](https://platform.claude.com/docs/en/about-claude/pricing),
read on 26 December 2026, and the shape of the scripted agent's runs: 2,567 agent
turns, about 2,000 tokens of rules and tool descriptions at the start of each
prompt, and about 180 more tokens with each turn.

<details>
<summary>Estimated price of one sweep on paid models</summary>

| model | no caching | prompt-cached | cached + Batch API |
|---|---|---|---|
| Claude Haiku 5.5 | $0.85 | $0.58 | $0.29 |
| Claude Sonnet 5.6 | $16.91 | $11.24 | $5.62 |
| Claude Opus 5.6 | $33.81 | $22.49 | $11.24 |

</details>

```bash
PYTHONPATH=src python -m arlab cost --agent stub-careful
```

Treat these as the lowest likely prices, because a real agent says more and takes
more turns when it gets lost. I haven't chosen a paid provider.

## Run it

You don't need to install the package, since every command runs from `src/`. The
lab depends only on `numpy`. `make check` also needs `ruff` and `pytest`.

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

`pip install -e .` also gives you the `lab` command, and `lab --help` lists
everything.

## Layout

| Path | What's there |
|---|---|
| [`docs/`](docs/) | The documentation site. `docs/index.html` opens in any browser |
| [`SCHEMA.md`](SCHEMA.md) | The format of the export that a front end reads. It has a version number, and changes are announced |
| [`TUTORIAL.md`](TUTORIAL.md) | A step-by-step walkthrough with diagrams |
| `src/arlab/domain/` | The database, the 13 tools, `policy.md` and its rule checks |
| `src/arlab/tasks/` | The 93 jobs and their format (the code calls a job a task) |
| `src/arlab/harness/` | Run store, runner, grader and scripted caller |
| `src/arlab/metrics/` | `pass^k`, `pass@k`, and the cluster and paired bootstraps |
| `src/arlab/taxonomy/` | Failure labels |
| `src/arlab/gate/` | The early warning: its inputs and classifier |
| `exports/sample/` | A made-up export that fills in every field |

The suite checks itself: a test requires that a perfect solver passes all 93 jobs
(`tests/test_harness.py::TestSuite`). The first time it ran, it found five real
bugs. It also means that a job nobody could pass never gets into a sweep.

## Licence

MIT. I built it on an M3 MacBook with 16 GB of memory. The lab itself needs no
graphics card. The model runs used the laptop's built-in graphics through Ollama.
