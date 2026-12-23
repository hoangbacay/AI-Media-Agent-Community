"""Create an offline SVG from a local retention CSV. Never replace a file."""

# SPDX-License-Identifier: MIT
from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ai_media_agent.core import AmaError
from ai_media_agent.retention import analyse, load_curve


def draw(curve, lang="en"):
    result = analyse(curve)
    vi = lang == "vi"
    points = curve.points
    end = max(curve.duration or 100.0, points[-1][0])
    ceiling = max(100, math.ceil(max(y for _, y in points) / 20) * 20)
    width = 1072
    x = lambda t: 96 + width * t / end
    y = lambda v: 465 - 258 * v / ceiling
    unit = "s" if result["axis"] == "seconds" else "%"
    title = "Giữ chân người xem" if vi else "Audience retention"
    label = "Đoạn giảm mạnh nhất" if vi else "Largest flagged drop"
    detail = "Chưa phát hiện đoạn giảm mạnh" if vi else "No sharp drop flagged"
    note = (
        "Biểu đồ chỉ ra thời điểm, chưa xác định nguyên nhân."
        if vi
        else "The curve shows when viewers left. Review the footage to find out why."
    )
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1240 600" width="1240" height="600" role="img" aria-labelledby="head info">',
        f'<title id="head">{title}</title>',
        '<desc id="info"></desc>',
        '<rect width="1240" height="600" rx="26" fill="#101f32"/>',
        '<g font-family="DejaVu Sans,Arial,sans-serif" fill="#f1f7fb">',
        '<path fill="#45dfc2" d="M55 40h8v22h-8zm14-10h8v32h-8zm14 6 19 13-19 13z"/>',
    ]

    def txt(a, b, value, size=19, color="#f1f7fb", weight="normal", anchor="start"):
        svg.append(
            f'<text x="{a:g}" y="{b:g}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" fill="{color}">{escape(str(value))}</text>'
        )

    txt(115, 56, "AI MEDIA AGENT   /   COMMUNITY", 18, "#46dfc2", "bold")
    txt(
        1168,
        56,
        f"{len(points)} " + ("điểm đo" if vi else "samples"),
        18,
        "#b1c3d6",
        anchor="end",
    )
    txt(53, 129, title, 42, weight="bold")
    for i in range(5):
        v = ceiling * i / 4
        svg.append(
            f'<path d="M96 {y(v):.2f}h{width}" stroke="#31465a" stroke-width="1.5"/>'
        )
        txt(80, y(v) + 6, f"{v:g}%", 16, "#b1c3d6", anchor="end")
    for i in range(7):
        t = end * i / 6
        txt(x(t), 502, f"{t:.4g}{unit}", 17, "#b1c3d6", anchor="middle")
    chosen = result["drops"][0] if result["drops"] else None
    if chosen:
        a, b, n = chosen["start"], chosen["end"], chosen["drop"]
        detail = f"{a:g}{unit} – {b:g}{unit}   /   −{n:g} " + ("điểm %" if vi else "pp")
        svg.append(
            f'<rect x="{x(a):.2f}" y="194" width="{x(b) - x(a):.2f}" height="271" rx="3" fill="#feb177" opacity=".13"/>'
        )
        txt(1168, 99, label, 18, "#b1c3d6", anchor="end")
    txt(1168, 140, detail, 27, "#ffb47c", "bold", "end")
    svg[2] = f'<desc id="info">{escape(detail + ". " + note)}</desc>'
    xy = " ".join(f"{x(t):.2f},{y(v):.2f}" for t, v in points)
    svg += [
        f'<polygon points="{x(points[0][0]):.2f},465 {xy} {x(points[-1][0]):.2f},465" fill="#48d8c4" opacity=".085"/>',
        f'<polyline points="{xy}" fill="none" stroke="#45dfc2" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"/>',
    ]
    if chosen:
        for (t, v), (t1, v1) in zip(points, points[1:]):
            if t1 <= a or t >= b:
                continue
            left, right = max(a, t), min(b, t1)
            vl = v + (v1 - v) * (left - t) / (t1 - t)
            vr = v + (v1 - v) * (right - t) / (t1 - t)
            svg.append(
                f'<path d="M{x(left):.2f} {y(vl):.2f} L{x(right):.2f} {y(vr):.2f}" stroke="#ffb47c" stroke-width="7" stroke-linecap="round"/>'
            )
    if len(points) <= 80:
        for t, v in points:
            color = "#ffb47c" if chosen and a <= t <= b else "#45dfc2"
            svg.append(
                f'<circle cx="{x(t):.2f}" cy="{y(v):.2f}" r="5" fill="{color}" stroke="#101f32" stroke-width="2"/>'
            )
    svg.append('<path d="M55 530H1185" stroke="#31465a" stroke-width="1.5"/>')
    txt(55, 572, note, 19, "#c1d1e0")
    svg.append("</g></svg>")
    return "\n".join(svg) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--lang", choices=("vi", "en"), default="en")
    parser.add_argument("--unit", choices=("seconds", "clock", "percent", "ratio"))
    parser.add_argument("--duration", type=float)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".svg":
        parser.error("Choose a new .svg path.")
    try:
        curve = load_curve(args.input, args.unit, args.duration)
        chart = draw(curve, args.lang)
        with args.output.open("x", encoding="utf-8", newline="\n") as f:
            f.write(chart)
        for warning in curve.warnings + curve.assumptions:
            print(warning, file=sys.stderr)
    except (OSError, AmaError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
