"""Draw docs/img/hero.svg, the ten-second moment, from the real E17 replay trace.

The picture is the step in the reconnect-first recovery where every door screen
already shows the current update, a naive status board therefore calls the
incident closed, and Wrong Door keeps it open because an old paper sheet is
still on UD2.218A. Every word on the boards and the sign comes from that trace
step (the same trace tools/check_trace.py checks); if no such step exists the
tool refuses to draw.

    python tools/make_hero.py            # writes docs/img/hero.svg
"""
from __future__ import annotations

import io
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "img" / "hero.svg"
OUT_DARK = ROOT / "docs" / "img" / "hero-dark.svg"
DOOR = "UD2.218A"
CAPTION = "Every screen is updated. The paper is not. Wrong Door knows the difference."


def moment(trace: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Return (step, door) for the first step where screens are current but old paper is up."""
    for step in trace["branches"]["reconnect_first"]["steps"]:
        door = step["doors"].get(DOOR) or {}
        screens_current = all(d["screen_kind"] == "current" and d["reported_rev"] == d["required_rev"]
                              for d in step["doors"].values() if d["display"])
        door_current = door.get("display") and door.get("reported_rev") == door.get("required_rev")
        if (step["naive_closed"] and not step["closed"] and screens_current and door_current
                and door.get("paper_stale") and door.get("last_counted_card")):
            return step, door
    raise SystemExit("make_hero: the trace has no step with current screens and an old sheet up")


def _short(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _lines(x: int, y: int, rows: List[Tuple[str, str]], size: int = 15, gap: int = 22) -> str:
    out = []
    for i, (cls, text) in enumerate(rows):
        out.append(f'<text x="{x}" y="{y + i * gap}" class="{cls}" font-size="{size}">{escape(text)}</text>')
    return "".join(out)


def render(trace: Dict[str, Any], dark: bool = False) -> str:
    step, door = moment(trace)
    card = door["last_counted_card"]["card"]
    redirects = card["redirects"]
    sheet = door["paper_stale"][0]
    reason = next(r for r in step["reasons"] if sheet in r)
    when = step["event_time"][11:16]

    tickets = [("t-muted", _short(r["title"], 40)) for r in redirects]
    sign = []
    for r in redirects:
        sign.append(("sign-t", _short(r["title"], 40)))
        sign.append(("sign-go", f"→ go to {r['to_room']} at {r['to_start'][11:16]}"))
    naive_word = "closed" if step["naive_closed"] else "open"
    wd_word = "closed" if step["closed"] else "open"

    if dark:
        palette = {
            "bg": "#0f172a", "panel": "#1e293b", "border": "#334155",
            "sign_bg": "#0b1e4a", "sign_border": "#3b82f6", "sign_h": "#bfdbfe",
            "sign_t": "#f8fafc", "sign_go": "#93c5fd",
            "bad_bg": "#3b1619", "bad_border": "#ef4444",
            "good_bg": "#0d2f24", "good_border": "#10b981",
            "text": "#f1f5f9", "muted": "#cbd5e1", "heading": "#94a3b8",
            "bad": "#fca5a5", "good": "#6ee7b7", "cap": "#e2e8f0", "k": "#94a3b8",
        }
    else:
        palette = {
            "bg": "#f8fafc", "panel": "#ffffff", "border": "#e2e8f0",
            "sign_bg": "#0f172a", "sign_border": "#1d4ed8", "sign_h": "#93c5fd",
            "sign_t": "#f8fafc", "sign_go": "#93c5fd",
            "bad_bg": "#fee2e2", "bad_border": "#b91c1c",
            "good_bg": "#fef3c7", "good_border": "#b45309",
            "text": "#0f172a", "muted": "#334155", "heading": "#64748b",
            "bad": "#b91c1c", "good": "#92400e", "cap": "#334155", "k": "#64748b",
        }
    css = (f"text{{font-family:ui-sans-serif,system-ui,'Segoe UI',Roboto,sans-serif;fill:{palette['text']}}}"
           f".h{{font-weight:700;fill:{palette['heading']};letter-spacing:0.04em}}"
           f".t{{fill:{palette['text']}}}"
           f".t-muted{{fill:{palette['muted']}}}"
           f".sign-h{{font-weight:700;fill:{palette['sign_h']};letter-spacing:0.04em}}"
           f".sign-t{{fill:{palette['sign_t']}}}"
           f".sign-go{{font-weight:700;fill:{palette['sign_go']}}}"
           f".big{{font-weight:800}}.bad{{fill:{palette['bad']}}}.good{{fill:{palette['good']}}}"
           f".cap{{font-weight:600;fill:{palette['cap']}}}"
           f".k{{fill:{palette['k']}}}")
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 330" width="100%" '
        'role="img" aria-label="' + escape(
            f"Door {DOOR}, update {step['published_rev']}. A naive status board says {naive_word}; "
            f"Wrong Door says {wd_word}: {reason}. {CAPTION}") + '">',
        f"<style>{css}</style>",
        f'<rect width="1000" height="330" rx="12" fill="{palette["bg"]}"/>',
        _lines(24, 32, [("h", f"DOOR {DOOR} · UPDATE {step['published_rev']} PUBLISHED · {when} "
                              "· REAL FOSDEM 2025 SCHEDULE, SIMULATED INCIDENT")], size=12),
        # Panel 1: muted before card (old tickets people are holding).
        '<g>',
        f'<rect x="16" y="50" width="296" height="200" rx="12" fill="{palette["panel"]}" '
        f'stroke="{palette["border"]}" stroke-width="1.5"/>',
        _lines(34, 78, [("h", "OLD TICKETS THAT LEAD HERE")], size=12),
        _lines(34, 112, tickets, size=14, gap=26),
        "</g>",
        # Panel 2: high-contrast navy Wrong Door sign.
        '<g>',
        f'<rect x="328" y="50" width="336" height="200" rx="12" fill="{palette["sign_bg"]}" '
        f'stroke="{palette["sign_border"]}" stroke-width="2"/>',
        _lines(348, 78, [("sign-h", "THE SIGN ON THIS DOOR")], size=12),
        _lines(348, 112, sign, size=15, gap=23),
        "</g>",
        # Panel 3: the two verdicts.
        '<g>',
        f'<rect x="680" y="50" width="304" height="92" rx="12" fill="{palette["bad_bg"]}" '
        f'stroke="{palette["bad_border"]}" stroke-width="1.5"/>',
        _lines(698, 76, [("bad", "NAIVE STATUS BOARD")], size=11),
        _lines(698, 114, [("big bad", f"Incident {naive_word} ✓")], size=22),
        "</g>",
        '<g>',
        f'<rect x="680" y="158" width="304" height="92" rx="12" fill="{palette["good_bg"]}" '
        f'stroke="{palette["good_border"]}" stroke-width="1.5"/>',
        _lines(698, 184, [("good", "WRONG DOOR")], size=11),
        _lines(698, 212, [("big good", f"Still {wd_word}:")], size=18),
        _lines(698, 236, [("t", _short(reason, 44))], size=13),
        "</g>",
        _lines(24, 290, [("cap", CAPTION)], size=17),
        _lines(24, 315, [("k", "Drawn by tools/make_hero.py: every title, room, time, sheet "
                               "and verdict comes from the recorded replay trace.")], size=12),
        "</svg>",
    ]
    return "".join(parts) + "\n"


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from wrongdoor import drillscript
    trace = drillscript.run_trace_pair(io.StringIO(), commit="hero")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(trace), encoding="utf-8", newline="\n")
    OUT_DARK.write_text(render(trace, dark=True), encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)} and {OUT_DARK.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
