"""Build the documentation site and the README pictures.

Puts the page, styles, scripts and data from ``docs/src/`` into one file that
opens anywhere, with no server and no build tool::

    python scripts/build_docs.py

Writes ``docs/index.html`` and ``docs/img/*.svg``. To refresh the numbers first,
run ``scripts/build_docs_data.py``.
"""

from __future__ import annotations

import json
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "docs/src"
IMG = ROOT / "docs/img"
SCRIPTS = (
    "app.js",
    "characters.js",
    "widgets-story.js",
    "widgets-calls.js",
    "widgets-results.js",
    "widgets-build.js",
    "fx.js",
    "main.js",
)
COUNTED = (
    "*.md",
    "Makefile",
    "src/arlab/**/*.py",
    "src/arlab/**/*.md",
    "scripts/*",
    "tests/*.py",
    "docs/src/*.js",
    "docs/src/*.css",
    "docs/src/*.html",
)

# The README pictures carry their own background, so they read on light and dark.
BACK, PANEL, INK, SOFT = "#0d1334", "#17204f", "#eef2ff", "#abb6e2"
WIRE, FLOW, PASS, FAIL = "#3d4b90", "#3fe0ff", "#43e37b", "#ff5a6e"
MODEL_COLOURS = ("#3b9cf5", "#e8702a", "#00a888")
FONT = "'Chakra Petch', -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"


def line_counts() -> dict[str, int]:
    out: dict[str, int] = {}
    for pattern in COUNTED:
        for path in sorted(ROOT.glob(pattern)):
            if path.is_file() and "__pycache__" not in path.parts:
                out[path.relative_to(ROOT).as_posix()] = len(path.read_text("utf-8").splitlines())
    return out


def page(data: dict) -> str:
    html = (SRC / "index.template.html").read_text("utf-8")
    script = "'use strict';\n" + "\n".join((SRC / name).read_text("utf-8") for name in SCRIPTS)
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    html = html.replace("{{CSS}}", (SRC / "docs.css").read_text("utf-8"))
    html = html.replace("{{JS}}", script.replace("</script", "<\\/script"))
    return html.replace("{{DATA}}", payload)


def svg(width: int, height: int, label: str, body: str, style: str = "") -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" aria-label="{escape(label)}" '
        f'font-family="{FONT}">\n<style>{style}'
        "@media (prefers-reduced-motion: reduce){*{animation:none!important}}</style>\n"
        f'<rect width="{width}" height="{height}" rx="18" fill="{BACK}"/>\n{body}</svg>\n'
    )


def text(
    x: float,
    y: float,
    words: str,
    size: int = 15,
    fill: str = INK,
    weight: int = 500,
    anchor: str = "start",
) -> str:
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" '
        f'text-anchor="{anchor}">{escape(words)}</text>\n'
    )


def banner(data: dict) -> str:
    """A call running through the lab, five tries lighting five lamps.

    The characters come from ``docs/src/cast.json``: they are the ones
    ``characters.js`` draws on the site, saved with their colours filled in.
    """
    cast = json.loads((SRC / "cast.json").read_text("utf-8"))
    task = next(t for t in data["tasks"] if t["id"] == "reading-submit-ACC-5002")
    outcomes = task["outcomes"][data["models"][-1]["id"]]
    body = (
        '<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#101a4a"/><stop offset="1" stop-color="#1c1650"/></linearGradient></defs>\n'
        '<rect width="1000" height="400" rx="22" fill="url(#sky)"/>\n'
    )
    for i in range(48):
        x, y = (i * 211) % 991 + 5, (i * 97) % 250 + 8
        body += f'<circle class="star" style="animation-delay:{(i % 8) / 2}s" cx="{x}" cy="{y}" r="{0.8 + (i % 3) * 0.5}" fill="{INK}"/>\n'
    floor = "".join(f'<path d="M{500 + i * 36} 318L{500 + i * 150} 400"/>' for i in range(-8, 9))
    floor += "".join(f'<path d="M0 {y}H1000"/>' for y in (318, 332, 352, 382))
    body += f'<g stroke="#2a3890" stroke-width="1.4" fill="none">{floor}</g>\n'
    body += text(36, 62, "Agent Reliability Lab", 40, INK, 700)
    body += text(36, 94, "Will an AI agent get it right every time?", 19, SOFT)

    beams = ("M178 258Q300 170 420 250", "M548 232Q670 150 786 250")
    for i, path in enumerate(beams):
        body += f'<path class="flow" d="{path}" stroke="{FLOW}" stroke-width="2.5" stroke-dasharray="3 13" stroke-linecap="round" fill="none"/>\n'
        body += (
            f'<rect x="-7" y="-7" width="14" height="14" rx="3" fill="{FLOW}">'
            f'<animateMotion dur="2.2s" begin="{i * 1.1}s" repeatCount="indefinite" path="{path}"/></rect>\n'
        )
    for x, name in ((120, "Caller"), (482, "AI agent"), (850, "Marker")):
        body += f'<ellipse class="flow" cx="{x}" cy="342" rx="62" ry="13" fill="none" stroke="{FLOW}" stroke-width="2" stroke-dasharray="9 7"/>\n'
        body += text(x, 383, name, 15, INK, 700, "middle")
    body += f'<g transform="translate(120 264)"><g class="bob">{cast["caller"]}</g></g>\n'
    body += f'<g transform="translate(482 258)"><g class="bob" style="animation-delay:.6s">{cast["robot"]}</g></g>\n'
    body += f'<g transform="translate(850 262)"><g class="bob" style="animation-delay:1.2s">{cast["owl"]}</g></g>\n'

    body += f'<path d="M576 30Q772 78 968 30" stroke="{SOFT}" stroke-width="2.5" fill="none"/>\n'
    style = (
        ".flow{animation:flow 1s linear infinite}@keyframes flow{to{stroke-dashoffset:-32}}"
        ".star{animation:twinkle 4s ease-in-out infinite}@keyframes twinkle{0%,100%{opacity:.15}50%{opacity:.8}}"
        ".bob{animation:bob 3.2s ease-in-out infinite}@keyframes bob{50%{transform:translateY(-6px)}}"
        ".blink{transform-box:fill-box;transform-origin:center;animation:eyes 4.4s infinite}"
        "@keyframes eyes{0%,92%,100%{transform:scaleY(1)}95%{transform:scaleY(.12)}}"
    )
    for i, ok in enumerate(outcomes):
        x = 616 + i * 78
        u = (x - 576) / 392
        y = round(30 + 96 * u * (1 - u), 1)
        colour = PASS if ok else FAIL
        glass = f"M{x - 8} {y + 17}C{x - 25} {y + 30} {x - 16} {y + 55} {x} {y + 55}C{x + 16} {y + 55} {x + 25} {y + 30} {x + 8} {y + 17}Z"
        mark = "M-7 0l5 5 9-10" if ok else "M-6 -6l12 12M6 -6l-12 12"
        body += f'<path d="M{x} {y}v10" stroke="{SOFT}" stroke-width="2.5"/>\n'
        body += f'<rect x="{x - 7}" y="{y + 8}" width="14" height="9" rx="2" fill="#6b7cf0"/>\n'
        body += f'<path d="{glass}" fill="#273264" stroke="{WIRE}" stroke-width="2.5"/>\n'
        body += (
            f'<g class="l{i}"><path d="{glass}" fill="{colour}" style="filter:drop-shadow(0 0 9px {colour})"/>'
            f'<path transform="translate({x} {y + 37})" d="{mark}" stroke="#04180d" stroke-width="4" '
            'stroke-linecap="round" fill="none"/></g>\n'
        )
        start = 8 + i * 13
        style += (
            f".l{i}{{animation:l{i} 9s infinite}}@keyframes l{i}{{0%,{start}%{{opacity:0}}"
            f"{start + 2}%,94%{{opacity:1}}100%{{opacity:0}}}}"
        )
    body += text(
        968, 145, f"One job, five real tries: right {sum(outcomes)} times", 14, SOFT, 500, "end"
    )
    return svg(
        1000,
        400,
        "A caller, a robot agent and an owl that marks the call, with five lamps for five tries",
        body,
        style,
    )


def results_picture(data: dict) -> str:
    """pass^1, 3 and 5 for each model, with ranges."""
    body = text(32, 44, "How often is a job right every time?", 22, INK, 800)
    body += text(
        32, 68, "Share of jobs, averaged, with 95% ranges. 93 jobs, five tries each.", 14, SOFT
    )
    groups = [(1, "Once"), (3, "Three times in a row"), (5, "Five times in a row")]
    scale = 560 / 0.18
    y = 104
    style = "rect.bar{transform-box:fill-box;transform-origin:left;animation:grow 1.2s ease-out both}@keyframes grow{from{transform:scaleX(0)}}"
    for k, title in groups:
        body += text(32, y, title, 16, INK, 700)
        y += 14
        for model, colour in zip(data["models"], MODEL_COLOURS, strict=True):
            point = model["pass_hat"][k - 1]
            body += text(180, y + 14, model["name"], 14, SOFT, 500, "end")
            width = max(point["value"] * scale, 2)
            body += f'<rect class="bar" x="194" y="{y + 2}" width="{width:.1f}" height="16" rx="4" fill="{colour}"/>\n'
            low, high = 194 + point["ci_low"] * scale, 194 + point["ci_high"] * scale
            if point["ci_high"] > 0:
                body += f'<path d="M{low:.1f} {y + 10}H{high:.1f}M{low:.1f} {y + 5}v10M{high:.1f} {y + 5}v10" stroke="{INK}" stroke-width="1.5"/>\n'
            body += text(
                max(high, 194 + width) + 10, y + 15, f"{100 * point['value']:.1f}%", 14, INK, 700
            )
            y += 24
        y += 22
    return svg(880, y, "Reliability of three models at one, three and five tries", body, style)


def heatmap_picture(data: dict) -> str:
    """Every job for every model, coloured by tries that were right."""
    shades = [PANEL, "#1a6245", "#228b55", "#2fb968", "#43e37b", "#a5ffc9"]
    body = text(32, 44, "All 93 jobs, three models", 22, INK, 800)
    body += text(
        32,
        68,
        "One square per job. Brighter green means more of its five tries were right.",
        14,
        SOFT,
    )
    y = 92
    style = ".s{animation:pop .5s ease-out both}@keyframes pop{from{opacity:0}}"
    for model in data["models"]:
        body += text(32, y + 14, model["name"], 14, INK, 700)
        for i, task in enumerate(data["tasks"]):
            right = sum(task["outcomes"][model["id"]])
            col, row = i % 31, i // 31
            stroke = WIRE if right == 0 else shades[right]
            body += (
                f'<rect class="s" style="animation-delay:{i * 12}ms" x="{160 + col * 22}" y="{y + row * 22}" '
                f'width="17" height="17" rx="4" fill="{shades[right]}" stroke="{stroke}"/>\n'
            )
        y += 82
    body += text(32, y + 12, "Right on:", 13, SOFT)
    for n, shade in enumerate(shades):
        body += f'<rect x="{104 + n * 62}" y="{y}" width="15" height="15" rx="4" fill="{shade}" stroke="{WIRE}"/>\n'
        body += text(124 + n * 62, y + 12, f"{n}", 13, SOFT)
    body += text(480, y + 12, "of 5 tries", 13, SOFT)
    return svg(
        880,
        y + 36,
        "A grid of 93 jobs for each model, most of them dark: never done right",
        body,
        style,
    )


def gate_picture(data: dict) -> str:
    """AUC of the hand-over score, from the steps alone."""
    body = text(32, 44, "Can the first steps warn of a failure?", 22, INK, 800)
    body += text(32, 68, "AUC from the steps alone, with 95% range. 0.5 is a coin toss.", 14, SOFT)

    def x(v: float) -> float:
        return 250 + (v - 0.2) / 0.8 * 580

    y = 100
    rows = [(m, c, k) for m, c in zip(data["models"], MODEL_COLOURS, strict=True) for k in (3, 5)]
    body += f'<path d="M{x(0.5)} 84V{y + len(rows) * 30}" stroke="{FAIL}" stroke-width="2.5"/>\n'
    for model, colour, k in rows:
        score = data["gate"][model["id"]][f"steps{k}"]
        clear = score["low"] > 0.5
        ink = colour if clear else SOFT
        body += text(232, y + 5, f"{model['name']}, {k} steps", 14, INK, 500, "end")
        body += f'<path d="M{x(score["low"]):.1f} {y}H{x(score["high"]):.1f}" stroke="{ink}" stroke-width="5" stroke-linecap="round"/>\n'
        body += f'<circle cx="{x(score["auc"]):.1f}" cy="{y}" r="8" fill="{ink if clear else BACK}" stroke="{ink}" stroke-width="3"/>\n'
        body += text(x(score["high"]) + 14, y + 5, f"{score['auc']:.3f}", 14, INK, 700)
        y += 30
    body += text(x(0.5), y + 22, "coin toss", 13, INK, 700, "middle")
    body += text(
        32, y + 48, "Filled dot: beats a coin. Hollow dot: cannot be told from one.", 13, SOFT
    )
    return svg(880, y + 68, "Three of six early warning scores beat a coin toss", body)


def main() -> None:
    data = json.loads((SRC / "data.json").read_text("utf-8"))
    data["lines"] = line_counts()
    (ROOT / "docs/index.html").write_text(page(data), encoding="utf-8")
    IMG.mkdir(parents=True, exist_ok=True)
    for name, make in (
        ("banner", banner),
        ("results", results_picture),
        ("jobs", heatmap_picture),
        ("warning", gate_picture),
    ):
        (IMG / f"{name}.svg").write_text(make(data), encoding="utf-8")
    size = (ROOT / "docs/index.html").stat().st_size / 1024
    print(f"docs/index.html {size:.0f} KB, {len(list(IMG.glob('*.svg')))} pictures")


if __name__ == "__main__":
    main()
