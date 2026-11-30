"""Static SVG of the math-problems-solved chart for the /board/ snapshot (ADR 0015).

Same rules as the live app's renderer (web/app.js): one small multiple per feed on a shared
calendar-year axis, step lines through real source rows only, a start marker where each feed's
data begins. No script: each point is an <a> to its source row with a native <title> tooltip.
"""

from __future__ import annotations

import html
import math
from datetime import date, datetime, timezone

UNAVAILABLE = "temporarily unavailable"


def _day(d: str) -> float:
    return datetime.strptime(d[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()


def _pretty(d: str) -> str:
    try:
        x = date.fromisoformat(d[:10])
    except ValueError:
        return d
    return f"{x:%b} {x.day}, {x.year}"


def nice_scale(v: float) -> tuple[float, float]:
    """(vmax, step): integer step giving ~4 intervals (mirrors niceScale in web/app.js)."""
    raw = max(v, 1) / 4
    p = 10 ** math.floor(math.log10(raw))
    step = 10 * p
    for m in (1, 2, 2.5, 5, 10):
        if m * p >= raw and float(m * p).is_integer():
            step = m * p
            break
    return max(step, math.ceil(v / step) * step), step


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def tooltip_text(data: dict, s: dict, p: dict) -> str:
    feed = ((data.get("sources") or {}).get(s.get("source")) or {}).get("feed") or s.get("source")
    parts = [feed, f"{s.get('label')} · {_pretty(p['d'])}", p.get("label") or str(p.get("v"))]
    if p.get("split"):
        parts.append(" · ".join(f"{k}: {v}" for k, v in p["split"].items()))
    for k in ("note", "ref"):
        if p.get(k):
            parts.append(p[k])
    return "\n".join(str(x) for x in parts)


def render_svg(data: dict, width: int = 1000, panel_h: int = 200) -> str:
    series = [s for s in data.get("series") or [] if s.get("points")]
    panels = data.get("panels") or []
    if not series:
        return f'<p class="muted">Math feeds {UNAVAILABLE}.</p>'
    ml, mr, mt, mb, head = 46, 14, 18, 20, 34
    days = [_day(p["d"]) for s in series for p in s["points"]]
    t0 = min(days) - 30 * 86400
    try:
        gen = datetime.fromisoformat(str(data.get("generated_at"))).timestamp()
    except ValueError:
        gen = max(days)
    t1 = max(max(days), gen) + 10 * 86400
    W = width

    def x(t: float) -> float:
        return ml + (t - t0) / (t1 - t0) * (W - ml - mr)

    out, yoff = [], 0
    for panel in panels:
        ps = [s for s in series if s.get("panel") == panel.get("id")]
        top = yoff + head
        out.append(f'<text x="{ml}" y="{yoff + 14}" class="pt">{_e(panel.get("title", "").upper())}</text>')
        lx = ml
        if not ps:
            out.append(f'<text x="{ml}" y="{yoff + 28}" class="un">{UNAVAILABLE}</text>')
            yoff += head + 24
            continue
        for s in ps:
            dash = ' stroke-dasharray="5 4"' if s.get("dashed") else ""
            out.append(f'<line x1="{lx}" x2="{lx + 14}" y1="{yoff + 25}" y2="{yoff + 25}" stroke="{_e(s["color"])}" stroke-width="2"{dash}/>'
                       f'<text x="{lx + 18}" y="{yoff + 28}" class="lg">{_e(s["label"])}</text>')
            lx += 26 + 6.2 * len(s["label"])
        unit = panel.get("unit")
        vmax, step = (100, 25) if unit == "%" else nice_scale(max(p["v"] for s in ps for p in s["points"]))

        def y(v: float) -> float:
            return top + mt + (1 - v / vmax) * (panel_h - mt - mb)

        y0, y1 = int(datetime.fromtimestamp(t0, timezone.utc).year), int(datetime.fromtimestamp(t1, timezone.utc).year)
        for yr in range(y0, y1 + 1):
            for q in range(4):
                t = datetime(yr, q * 3 + 1, 1, tzinfo=timezone.utc).timestamp()
                if t0 <= t <= t1:
                    cls = "g" if q else "g yr"
                    out.append(f'<line x1="{x(t):.1f}" x2="{x(t):.1f}" y1="{top + mt}" y2="{top + panel_h - mb}" class="{cls}"/>')
                    if not q:
                        out.append(f'<text x="{x(t) + 3:.1f}" y="{top + panel_h - 5}" class="ax">{yr}</text>')
        for i in range(int(round(vmax / step)) + 1):
            v = step * i
            lab = f"{v:g}%" if unit == "%" else f"{round(v)}"
            out.append(f'<line x1="{ml}" x2="{W - mr}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="g"/>'
                       f'<text x="{ml - 4}" y="{y(v) + 3:.1f}" text-anchor="end" class="ax">{lab}</text>')
        first = min(ps, key=lambda s: s.get("start") or "9999")
        if first.get("start"):
            sx = x(_day(first["start"]))
            label = f'{first.get("start_note") or "series begins"} · {_pretty(first["start"])}'
            anchor, tx, label = (("end", sx - 4, label + " ◂") if sx > W * 0.55 else ("start", sx + 4, "▸ " + label))
            out.append(f'<line x1="{sx:.1f}" x2="{sx:.1f}" y1="{top + mt - 6}" y2="{top + panel_h - mb}" class="sm"/>'
                       f'<text x="{tx:.1f}" y="{top + mt - 7}" text-anchor="{anchor}" class="sl">{_e(label)}</text>')
        for s in ps:
            pts = [(x(_day(p["d"])), y(p["v"]), p) for p in s["points"]]
            d = "".join((f" H{px:.1f} V{py:.1f}" if i else f"M{px:.1f} {py:.1f}") for i, (px, py, _) in enumerate(pts))
            dash = ' stroke-dasharray="5 4"' if s.get("dashed") else ""
            out.append(f'<path d="{d}" fill="none" stroke="{_e(s["color"])}" stroke-width="1.8"{dash}/>')
            r = 1.8 if len(pts) > 60 else 2.8
            for px, py, p in pts:
                tip = _e(tooltip_text(data, s, p))
                url = p.get("url") if str(p.get("url") or "").startswith("https://") else None
                dot = f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{r}" fill="{_e(s["color"])}"><title>{tip}</title></circle>'
                out.append(f'<a href="{_e(url)}" target="_blank" rel="noopener noreferrer">{dot}</a>' if url else dot)
        yoff += head + panel_h + 6
    style = ("<style>.pt{fill:#eaf7ff;font:600 11px ui-monospace,Menlo,monospace;letter-spacing:1.5px}"
             ".lg,.ax{fill:#8aa0b4;font:10px ui-monospace,Menlo,monospace}.sl{fill:#a9bccd;font:9.5px ui-monospace,Menlo,monospace}"
             ".un{fill:#ff6b6b;font:10px ui-monospace,monospace}.g{stroke:#16263a}.g.yr{stroke:#2a4766}"
             ".sm{stroke:#6c8299;stroke-dasharray:2 3}</style>")
    return (f'<svg class="math-svg" viewBox="0 0 {W} {yoff}" role="img" '
            f'aria-label="{_e(data.get("title") or "Math problems solved")}: line chart" '
            f'xmlns="http://www.w3.org/2000/svg">{style}<rect width="{W}" height="{yoff}" fill="#060a10"/>'
            + "".join(out) + "</svg>")


def render_section(data: dict) -> str:
    """The /board/ section: chart, attribution, caveats. Plain HTML; no script."""
    srcs = list((data.get("sources") or {}).values())
    links = " · ".join(
        f'<a href="{_e(s.get("page") or s.get("url"))}" target="_blank" rel="noopener noreferrer">{_e(s.get("feed"))}</a>'
        f' ({_e(s.get("license"))}{", " + _e(s.get("status")) if s.get("status") not in (None, "ok") else ""})'
        for s in srcs)
    attrib = " · ".join(_e(s.get("attribution")) for s in srcs if s.get("attribution"))
    cav = "".join(f"<li>{_e(c)}</li>" for c in data.get("caveats") or [])
    return (f'<section class="math"><h2>Math problems solved</h2>'
            f'<p class="muted">Erdős problems database, Epoch AI open problems by solver, and the FrontierMath frontier, '
            f'on one calendar-year axis. Hover a point for its source row; click to open it.</p>'
            f'<div class="mathwrap">{render_svg(data)}</div>'
            f'<p class="muted">Data: {links}</p><p class="muted">{attrib}</p><ul class="muted cav">{cav}</ul></section>')
