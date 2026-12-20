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


def _reveal(at: float, total: float = 4.0) -> str:
    """Fade a panel in at `at` seconds, then hold. Without SMIL the panel is simply shown."""
    k = round(at / total, 3)
    return (f'<animate attributeName="opacity" values="0;0;1;1" keyTimes="0;{k};{min(1.0, k + 0.12)};1" '
            f'dur="{total}s" fill="freeze"/>')


def render(trace: Dict[str, Any], dark: bool = False) -> str:
    step, door = moment(trace)
    card = door["last_counted_card"]["card"]
    redirects = card["redirects"]
    sheet = door["paper_stale"][0]
    reason = next(r for r in step["reasons"] if sheet in r)
    when = step["event_time"][11:16]

    tickets = [("t", _short(r["title"], 40)) for r in redirects]
    sign = []
    for r in redirects:
        sign.append(("t", _short(r["title"], 40)))
        sign.append(("go", f"→ go to {r['to_room']} at {r['to_start'][11:16]}"))
    naive_word = "closed" if step["naive_closed"] else "open"
    wd_word = "closed" if step["closed"] else "open"

    if dark:
        palette = {
            "bg": "#0f172a", "panel": "#1e293b", "border": "#475569", "sign_border": "#60a5fa",
            "bad_bg": "#3b1619", "bad_border": "#f87171", "good_bg": "#0d2f24", "good_border": "#34d399",
            "text": "#f1f5f9", "heading": "#cbd5e1", "go": "#93c5fd",
            "bad": "#fca5a5", "good": "#6ee7b7", "cap": "#e2e8f0", "k": "#94a3b8",
        }
    else:
        palette = {
            "bg": "#fbfbfa", "panel": "#fff", "border": "#d0d0d0", "sign_border": "#0b5cad",
            "bad_bg": "#fff4f2", "bad_border": "#f04438", "good_bg": "#ecfdf3", "good_border": "#12b76a",
            "text": "#1d1d1f", "heading": "#555", "go": "#0b5cad",
            "bad": "#b42318", "good": "#05603a", "cap": "#333", "k": "#666",
        }
    css = (f"text{{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;fill:{palette['text']}}}"
           f".h{{font-weight:700;fill:{palette['heading']}}}.t{{fill:{palette['text']}}}"
           f".go{{font-weight:700;fill:{palette['go']}}}"
           f".big{{font-weight:800}}.bad{{fill:{palette['bad']}}}.good{{fill:{palette['good']}}}"
           f".cap{{font-style:italic;fill:{palette['cap']}}}"
           f".k{{fill:{palette['k']}}}")
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 330" width="100%" '
        'role="img" aria-label="' + escape(
            f"Door {DOOR}, update {step['published_rev']}. A naive status board says {naive_word}; "
            f"Wrong Door says {wd_word}: {reason}. {CAPTION}") + '">',
        f"<style>{css}</style>",
        f'<rect width="1000" height="330" fill="{palette["bg"]}"/>',
        _lines(24, 32, [("h", f"Door {DOOR} · update {step['published_rev']} published · {when} "
                              "· real FOSDEM 2025 schedule, simulated incident")], size=14),
        # Panel 1: the old tickets people are holding.
        '<g opacity="1">' + _reveal(0.0),
        f'<rect x="16" y="50" width="300" height="200" rx="10" fill="{palette["panel"]}" '
        f'stroke="{palette["border"]}"/>',
        _lines(32, 78, [("h", "Old tickets that lead here")], size=14),
        _lines(32, 110, tickets),
        "</g>",
        # Panel 2: the sign on the door.
        '<g opacity="1">' + _reveal(0.9),
        f'<rect x="332" y="50" width="330" height="200" rx="10" fill="{palette["panel"]}" '
        f'stroke="{palette["sign_border"]}" stroke-width="2"/>',
        _lines(348, 78, [("h", "The sign on this door")], size=14),
        _lines(348, 110, sign, gap=21),
        "</g>",
        # Panel 3: the two boards.
        '<g opacity="1">' + _reveal(1.8),
        f'<rect x="678" y="50" width="306" height="92" rx="10" fill="{palette["bad_bg"]}" '
        f'stroke="{palette["bad_border"]}"/>',
        _lines(694, 76, [("h", "A naive status board")], size=14),
        _lines(694, 112, [("big bad", f"Incident {naive_word} ✓")], size=22),
        "</g>",
        '<g opacity="1">' + _reveal(2.6),
        f'<rect x="678" y="158" width="306" height="92" rx="10" fill="{palette["good_bg"]}" '
        f'stroke="{palette["good_border"]}"/>',
        _lines(694, 184, [("h", "Wrong Door")], size=14),
        _lines(694, 212, [("big good", f"Still {wd_word}:")], size=18),
        _lines(694, 236, [("t", _short(reason, 44))], size=13),
        "</g>",
        _lines(24, 292, [("cap", CAPTION)], size=19),
        _lines(24, 318, [("k", "Drawn by tools/make_hero.py: every title, room, time, sheet "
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
