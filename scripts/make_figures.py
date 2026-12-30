"""Render the figures used in the README and the tutorial, from a real export.

Run after ``lab export``::

    PYTHONPATH=src python scripts/make_figures.py

Writes SVGs into ``tutorial/diagrams/``. Every figure is drawn from
``exports/latest.json``, so a figure can never disagree with the numbers.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

OUT = Path("tutorial/diagrams")
EXPORT = Path("exports/latest.json")

INK = "#4a3a2e"
MUTED = "#8f7a68"
COLOURS = {
    "stub-careful": "#3a6ea8",
    "stub-hasty": "#bd6428",
    "stub-stubborn": "#178f70",
}


def _style(ax: plt.Axes) -> None:
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(MUTED)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.yaxis.label.set_color(INK)
    ax.xaxis.label.set_color(INK)
    ax.title.set_color(INK)


def reliability_decay(doc: dict) -> None:
    """pass^k against k, with confidence bands: the headline figure."""
    fig, ax = plt.subplots(figsize=(6.4, 4.0), dpi=110)
    for agent in doc["metrics"]["by_agent"]:
        name = agent["agent_id"]
        ks = [p["k"] for p in agent["pass_hat"]]
        vs = [p["value"] for p in agent["pass_hat"]]
        lo = [p["ci_low"] for p in agent["pass_hat"]]
        hi = [p["ci_high"] for p in agent["pass_hat"]]
        colour = COLOURS.get(name, MUTED)
        ax.plot(ks, vs, marker="o", ms=4, color=colour, label=name, lw=1.8)
        ax.fill_between(ks, lo, hi, color=colour, alpha=0.14, linewidth=0)
    ax.set_xlabel("k  (consecutive trials that must all succeed)")
    ax.set_ylabel("pass^k")
    ax.set_title("Reliability decays with k.  Bands are 95% CI, bootstrapped over tasks.",
                 fontsize=10, loc="left")
    ax.set_ylim(0, 1)
    ax.set_xticks(ks)
    ax.grid(axis="y", color=MUTED, alpha=0.18, lw=0.6)
    ax.legend(frameon=False, fontsize=9, labelcolor=INK)
    _style(ax)
    fig.tight_layout()
    fig.savefig(OUT / "reliability-decay.svg", format="svg", transparent=True)
    plt.close(fig)


def gate_tradeoff(doc: dict) -> None:
    """What a handoff buys, against the only baseline that matters.

    Handing off a random fraction f of attempts costs f interventions and
    catches f of the failures, so the identity line is random handoff. A gate
    only earns its place above that line.
    """
    curve = doc["metrics"]["gate_curve"]
    if not curve:
        return
    by_agent: dict[str, list[dict]] = {}
    for point in curve:
        by_agent.setdefault(point["agent_id"], []).append(point)

    fig, (left, right) = plt.subplots(1, 2, figsize=(9.6, 4.0), dpi=110, sharex=True)
    left.plot([0, 1], [0, 1], ls="--", lw=1.2, color=MUTED, label="random handoff")
    for name, points in sorted(by_agent.items()):
        points = sorted(points, key=lambda p: p["handoffs_per_run"])
        x = [p["handoffs_per_run"] for p in points]
        colour = COLOURS.get(name, MUTED)
        left.plot(x, [p["failures_avoided"] for p in points], marker="o", ms=3,
                  lw=1.8, color=colour, label=name)
        right.plot(x, [p["success_kept"] for p in points], marker="o", ms=3,
                   lw=1.8, color=colour, label=name)

    left.set_ylabel("failures caught before completion")
    left.set_title("Benefit: above the dashed line beats guessing.", fontsize=10,
                   loc="left")
    right.set_ylabel("the agent's successes still kept")
    right.set_title("Cost: successes given away.", fontsize=10, loc="left")
    for ax in (left, right):
        ax.set_xlabel("human interventions per task attempt")
        ax.set_ylim(0, 1.02)
        ax.set_xlim(0, 1.0)
        ax.grid(color=MUTED, alpha=0.18, lw=0.6)
        _style(ax)
    left.legend(frameon=False, fontsize=9, labelcolor=INK, loc="lower right")
    fig.tight_layout()
    fig.savefig(OUT / "gate-tradeoff.svg", format="svg", transparent=True)
    plt.close(fig)


def failure_distribution(doc: dict) -> None:
    """Which failures each agent actually produces."""
    rows = doc["metrics"]["failure_distribution"]
    if not rows:
        return
    agents = sorted({r["agent_id"] for r in rows})
    modes = sorted({r["mode"] for r in rows})
    index = {m: i for i, m in enumerate(modes)}
    width = 0.8 / len(agents)
    fig, ax = plt.subplots(figsize=(7.2, 4.2), dpi=110)
    for offset, agent in enumerate(agents):
        shares = [0.0] * len(modes)
        for row in rows:
            if row["agent_id"] == agent:
                shares[index[row["mode"]]] = row["share"]
        positions = [i + offset * width - 0.4 + width / 2 for i in range(len(modes))]
        ax.barh(positions, shares, height=width, color=COLOURS.get(agent, MUTED),
                label=agent)
    ax.set_yticks(range(len(modes)))
    ax.set_yticklabels([m.replace("_", " ") for m in modes], fontsize=9)
    ax.set_xlabel("share of that agent's failing runs")
    ax.set_title("Failure modes, read off the traces.  A run can carry several.",
                 fontsize=10, loc="left")
    ax.grid(axis="x", color=MUTED, alpha=0.18, lw=0.6)
    ax.legend(frameon=False, fontsize=9, labelcolor=INK, loc="lower right")
    _style(ax)
    fig.tight_layout()
    fig.savefig(OUT / "failure-distribution.svg", format="svg", transparent=True)
    plt.close(fig)


def main() -> int:
    """Render every figure. Returns a process exit code."""
    if not EXPORT.exists():
        print(f"{EXPORT} not found; run `make export` first", file=sys.stderr)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    doc = json.loads(EXPORT.read_text(encoding="utf-8"))
    if not doc["export"].get("is_real_data", False):
        print("refusing to draw figures from a synthetic export", file=sys.stderr)
        return 1
    reliability_decay(doc)
    gate_tradeoff(doc)
    failure_distribution(doc)
    print(f"wrote {len(list(OUT.glob('*.svg')))} figures to {OUT}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
