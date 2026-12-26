"""Estimate what a model-backed sweep would cost, from measured trace shapes.

The runner enforces a hard dollar cap, but a cap is no substitute for knowing
the number before you start. This module multiplies the **measured** shape of
the scripted sweep - how many agent turns a run takes, how much context has
accumulated by each turn - by a published rate card.

It is an estimate and says so. Two things it cannot know until a model is
actually run: how verbose a real agent is, and how many extra turns it takes
when it gets lost. Both push the figure up, so treat it as a floor.

Rates read from platform.claude.com/docs/en/about-claude/pricing on 2026-12-26.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from arlab.records import Run

#: Rate card date, so a stale estimate is obvious.
RATES_READ_ON = "2026-12-26"
RATES_SOURCE = "https://platform.claude.com/docs/en/about-claude/pricing"


@dataclass(frozen=True)
class Rate:
    """Per-million-token prices for one model.

    Attributes:
        model: Display name.
        input_per_mtok: Base input price.
        output_per_mtok: Output price.
        cache_write_per_mtok: 5-minute cache write.
        cache_hit_per_mtok: Cache read.
    """

    model: str
    input_per_mtok: float
    output_per_mtok: float
    cache_write_per_mtok: float
    cache_hit_per_mtok: float


#: Published list prices, no discounts applied.
RATES: dict[str, Rate] = {
    "haiku-5.5": Rate("Claude Haiku 5.5", 0.10, 0.50, 0.125, 0.01),
    "sonnet-5.6": Rate("Claude Sonnet 5.6", 2.00, 10.00, 2.50, 0.10),
    "opus-5.6": Rate("Claude Opus 5.6", 4.00, 20.00, 5.00, 0.20),
}

#: The static prefix every turn repeats: the policy, the 13 tool schemas and the
#: framing. Measured from policy.md and the tool specs, rounded up.
STATIC_PREFIX_TOKENS = 2_000
#: Tokens a tool result and the turn's bookkeeping add to the context.
TOKENS_PER_STEP = 180
#: Tokens a turn produces: a short plan plus one tool call or message.
OUTPUT_TOKENS_PER_TURN = 160


@dataclass(frozen=True)
class CostEstimate:
    """What one sweep would cost on one model.

    Attributes:
        model: Rate card used.
        n_runs: Runs in the sweep.
        n_turns: Total agent turns, measured from the traces.
        input_tokens / cached_tokens / output_tokens: Projected totals.
        usd: Projected spend.
        usd_batched: The same with the Batch API's 50% discount.
        caching: Whether prompt caching was assumed.
    """

    model: str
    n_runs: int
    n_turns: int
    input_tokens: int
    cached_tokens: int
    output_tokens: int
    usd: float
    usd_batched: float
    caching: bool


def turns_in(run: Run) -> int:
    """Return how many turns the agent took: every step but the user's replies."""
    return sum(1 for s in run.steps if not (s.kind == "message" and s.role == "user"))


def estimate(
    runs: list[Run],
    rate_key: str = "sonnet-5.6",
    *,
    caching: bool = True,
) -> CostEstimate:
    """Project the cost of running ``runs`` against a model.

    Args:
        runs: Scripted runs whose shape stands in for the model-backed ones.
        rate_key: A key of :data:`RATES`.
        caching: Whether to assume the static prefix is prompt-cached. Without
            caching it is re-sent in full on every turn, which is most of the
            bill.

    Returns:
        A :class:`CostEstimate`.

    Raises:
        KeyError: If ``rate_key`` is unknown.
    """
    rate = RATES[rate_key]
    fresh = cached = output = 0
    total_turns = 0
    for run in runs:
        turns = turns_in(run)
        total_turns += turns
        for turn in range(turns):
            grown = TOKENS_PER_STEP * turn
            if caching and turn > 0:
                cached += STATIC_PREFIX_TOKENS
                fresh += grown
            else:
                fresh += STATIC_PREFIX_TOKENS + grown
            output += OUTPUT_TOKENS_PER_TURN

    usd = (
        fresh / 1e6 * rate.input_per_mtok
        + cached / 1e6 * rate.cache_hit_per_mtok
        + output / 1e6 * rate.output_per_mtok
    )
    if caching:
        # One cache write per run pays for the prefix the rest of the run reads.
        usd += len(runs) * STATIC_PREFIX_TOKENS / 1e6 * rate.cache_write_per_mtok
    return CostEstimate(
        model=rate.model,
        n_runs=len(runs),
        n_turns=total_turns,
        input_tokens=fresh,
        cached_tokens=cached,
        output_tokens=output,
        usd=round(usd, 2),
        usd_batched=round(usd / 2, 2),
        caching=caching,
    )


def table(runs: list[Run]) -> str:
    """Return a plain-text estimate across every rate card."""
    lines = [
        f"Projected cost of one sweep: {len(runs)} runs, "
        f"{sum(turns_in(r) for r in runs)} agent turns",
        f"Rates read {RATES_READ_ON} from {RATES_SOURCE}. List prices, no discounts.",
        "",
        f"  {'model':<20} {'no caching':>12} {'cached':>10} {'cached+batch':>14}",
    ]
    for key, rate in RATES.items():
        plain = estimate(runs, key, caching=False)
        cheap = estimate(runs, key, caching=True)
        lines.append(
            f"  {rate.model:<20} {'$' + format(plain.usd, '.2f'):>12} "
            f"{'$' + format(cheap.usd, '.2f'):>10} "
            f"{'$' + format(cheap.usd_batched, '.2f'):>14}"
        )
    lines += [
        "",
        "An estimate from the scripted agent's trace shapes, not a measurement.",
        "A real agent is more verbose and takes more turns when it gets lost, so",
        "treat these as a floor. The runner enforces --cost-cap regardless.",
    ]
    return "\n".join(lines)
