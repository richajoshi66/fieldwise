"""Draw the risk-coverage curve as a static SVG for the README.

Plain SVG, no plotting library: the figure is regenerated with the results and
committed beside them. Colours are the first three slots of a palette that is
checked for colour-vision deficiency. The series end at the same point, so they
are named in a legend, and the constant scorer is also drawn dashed: colour is
never the only way to tell them apart.
"""

from collections.abc import Sequence
from typing import Any
from xml.sax.saxutils import escape

WIDTH, HEIGHT = 720, 420
LEFT, RIGHT, TOP, BOTTOM = 64, 28, 80, 56
SERIES_COLOURS = ("#257de0", "#f47230", "#00b894")
TEXT, MUTED, GRID = "#191919", "#666666", "#e5e5e5"


def _x(coverage: float) -> float:
    return LEFT + coverage * (WIDTH - LEFT - RIGHT)


def _y(risk: float, top_risk: float) -> float:
    return HEIGHT - BOTTOM - risk / top_risk * (HEIGHT - TOP - BOTTOM)


def _nice_top(value: float) -> float:
    for step in (0.01, 0.02, 0.025, 0.05, 0.1, 0.2, 0.25, 0.5, 1.0):
        if value <= step:
            return step
    return 1.0


def _step_path(curve: Sequence[dict[str, Any]], top: float) -> str:
    """A risk-coverage curve as steps: risk holds until coverage reaches the next point."""
    commands: list[str] = []
    previous = 0.0
    for point in curve:
        y = _y(point["risk"], top)
        commands.append(f"{'M' if not commands else 'L'}{_x(previous):.1f},{y:.1f}")
        commands.append(f"L{_x(point['coverage']):.1f},{y:.1f}")
        previous = point["coverage"]
    return " ".join(commands)


def _variant(confidence: dict[str, Any]) -> str:
    if confidence.get("images"):
        return f" ({escape(confidence['images'])})"
    variant = confidence.get("variant")
    return f" ({escape(variant)} degradation)" if variant else ""


def risk_coverage_svg(confidence: dict[str, Any]) -> str:
    scorers = confidence["scorers"]
    top = _nice_top(max(p["risk"] for s in scorers for p in s["curve"]) * 1.15)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
        f'width="{WIDTH}" height="{HEIGHT}" font-family="system-ui, sans-serif" '
        'role="img" aria-labelledby="title desc">',
        f'<title id="title">Risk-coverage on {escape(confidence["dataset"])} test</title>',
        '<desc id="desc">Error rate among automatically accepted fields against the '
        "share of fields accepted, for each way of scoring confidence.</desc>",
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#ffffff"/>',
        f'<text x="{LEFT}" y="22" font-size="15" font-weight="600" fill="{TEXT}">'
        "Errors let through vs. fields accepted automatically</text>",
        f'<text x="{LEFT}" y="38" font-size="12" fill="{MUTED}">'
        f"{escape(confidence['dataset'])} test split{_variant(confidence)}, "
        f"{confidence['fields']['test']} {escape(confidence.get('field_kind', 'amount fields'))}. "
        "Lower and further right is better."
        "</text>",
    ]
    for i in range(5):
        risk = top * i / 4
        y = _y(risk, top)
        parts.append(
            f'<line x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y:.1f}" y2="{y:.1f}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{LEFT - 8}" y="{y + 4:.1f}" font-size="11" fill="{MUTED}" '
            f'text-anchor="end">{risk * 100:g}%</text>'
        )
    for i in range(6):
        coverage = i / 5
        parts.append(
            f'<text x="{_x(coverage):.1f}" y="{HEIGHT - BOTTOM + 18}" font-size="11" '
            f'fill="{MUTED}" text-anchor="middle">{coverage * 100:g}%</text>'
        )
    parts += [
        f'<text x="{_x(0.5):.1f}" y="{HEIGHT - 14}" font-size="12" fill="{MUTED}" '
        'text-anchor="middle">Share of fields accepted without review (coverage)</text>',
        f'<text transform="translate(16 {_y(top / 2, top):.1f}) rotate(-90)" font-size="12" '
        f'fill="{MUTED}" text-anchor="middle">Error rate among accepted</text>',
    ]

    legend_x = float(LEFT)
    for scorer, colour in zip(scorers, SERIES_COLOURS, strict=False):
        curve = scorer["curve"]
        dash = "" if len(curve) > 1 else ' stroke-dasharray="6 4"'
        if len(curve) > 1:
            parts.append(
                f'<path d="{_step_path(curve, top)}" fill="none" stroke="{colour}" '
                'stroke-width="2" stroke-linejoin="round"/>'
            )
        else:  # one confidence for every field: a flat reference line
            y = _y(curve[0]["risk"], top)
            parts.append(
                f'<line x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y:.1f}" y2="{y:.1f}" '
                f'stroke="{colour}" stroke-width="2"{dash}/>'
            )
        parts += [
            f'<line x1="{legend_x:.1f}" x2="{legend_x + 22:.1f}" y1="58" y2="58" '
            f'stroke="{colour}" stroke-width="2"{dash}/>',
            f'<text x="{legend_x + 28:.1f}" y="62" font-size="12" fill="{TEXT}">'
            f"{escape(scorer['scorer'])}</text>",
        ]
        legend_x += 40 + 6.6 * len(scorer["scorer"])

    for point in confidence["operating_points"]:
        if point["threshold"] is None:
            continue
        x, y = _x(point["coverage"]), _y(1 - point["accepted_accuracy"], top)
        parts += [
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="#ffffff" '
            f'stroke="{SERIES_COLOURS[0]}" stroke-width="2"/>',
            f'<text x="{x - 8:.1f}" y="{y - 10:.1f}" font-size="11" fill="{TEXT}" '
            f'text-anchor="end">threshold for {point["target_accuracy"] * 100:g}%</text>',
        ]
    parts.append("</svg>")
    return "\n".join(parts) + "\n"
