"""Record the real live demo, step by step, as captioned screenshots and a looping GIF (automated, no narration).

    python tools/record_demo.py --site <folder that contains wrong_door/> --out docs/media

Drives Chromium (Playwright, a development-only dependency) through the built Pages site served locally:
the question on the landing page, "Check your ticket" against the real FOSDEM archive, the organiser's desk
with an old sheet still up while a naive status board already says closed, the door reporting, the sheet
reported down, and "All doors done". Each frame carries a caption bar saying it is an automated recording of
the real app. Writes step-N.png files and demo.gif (tools/make_gif.py).
"""
from __future__ import annotations

import argparse
import re
import functools
import http.server
import sys
import threading
from pathlib import Path
from typing import List

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.make_gif import make_gif, read_png, scale  # noqa: E402

LABEL = "Automated recording of the real Wrong Door app (no narration)"
# Selectors used below; tests/test_make_gif.py checks they exist in the app and in the browser tests.
SELECTORS = ["#status", "#replace-work", "#open-desk", "#doors tr", "#naive-toggle", "#naive-banner", "#incident",
             "#todo",
             "#tools > summary", "#wall-open", "#desk-sheet-reason", "#desk-sheet-remove button[type='submit']"]
TICKET = "history/ticket?room=K.4.401&day=2025-02-01&time=15:10&title=Swift"


def _serve(site: Path):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site))
    handler.log_message = lambda *a: None
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def _caption(page, text: str) -> None:
    page.evaluate("""([text, label]) => {
        let bar = document.getElementById("wd-recording-caption");
        if (!bar) {
            bar = document.createElement("div");
            bar.id = "wd-recording-caption";
            bar.style.cssText = "position:fixed;left:0;right:0;bottom:0;z-index:99999;background:#101828;" +
                "color:#fff;font:600 20px system-ui,sans-serif;padding:12px 18px;line-height:1.3";
            document.body.appendChild(bar);
        }
        bar.innerHTML = "";
        const main = document.createElement("div"); main.textContent = text;
        const small = document.createElement("div"); small.textContent = label;
        small.style.cssText = "font:400 13px system-ui,sans-serif;opacity:.75;margin-top:4px";
        bar.append(main, small);
    }""", [text, LABEL])


def record(site: Path, out: Path) -> List[Path]:
    from playwright.sync_api import expect, sync_playwright

    out.mkdir(parents=True, exist_ok=True)
    httpd = _serve(site)
    root = f"http://127.0.0.1:{httpd.server_address[1]}/wrong_door/"
    shots: List[Path] = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_context(viewport={"width": 1280, "height": 760}).new_page()

            def shot(caption: str) -> None:
                _caption(page, caption)
                path = out / f"step-{len(shots) + 1}.png"
                page.screenshot(path=str(path))
                shots.append(path)

            page.goto(root)
            shot("A real FOSDEM 2025 case: two Swift talks in one room swapped times.")
            page.goto(root + "live/?go=" + TICKET.replace("?", "%3F").replace("&", "%26").replace("=", "%3D")
                      .replace(":", "%3A"))
            expect(page.locator("body")).to_contain_text("More than one talk matches", timeout=90000)
            shot("'Swift, K.4.401, 15:10' matches two talks. Wrong Door asks which one you meant.")
            page.goto(root + "live/?moment=old-sheet-up")
            replace = page.locator("#replace-work")
            expect(page.locator("#status")).to_contain_text(re.compile("Ready|Keep it"), timeout=90000)
            if replace.is_visible():  # the ticket lookup above saved an exercise; the demo asks before replacing it
                replace.click()
            expect(page.locator("#status")).to_contain_text("Ready", timeout=90000)
            page.locator("#open-desk").click()
            expect(page.locator("#doors tr")).to_have_count(4, timeout=30000)
            page.locator("#naive-toggle").check()
            page.locator("#tools > summary").click()
            page.locator("#wall-open").click()
            expect(page.locator("#incident")).to_have_text("Not done yet", timeout=30000)
            page.wait_for_timeout(4000)  # let every door on the wall report update 3
            page.evaluate("window.scrollTo(0, 0)")
            shot("Every screen shows update 3. A naive status board says closed; the old sheet is still up.")
            page.locator("#desk-sheet-reason").fill("Taken down at the door")
            page.locator("#desk-sheet-remove button[type='submit']").click()
            expect(page.locator("#incident")).to_have_text("All doors done", timeout=30000)
            page.evaluate("window.scrollTo(0, 0)")
            shot("The old sheet is reported down. Only now: All doors done.")
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
    return shots


def main(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--site", required=True, help="folder containing the built wrong_door/ Pages site")
    ap.add_argument("--out", default="docs/media")
    ap.add_argument("--width", type=int, default=760)
    args = ap.parse_args(argv)
    shots = record(Path(args.site), Path(args.out))
    frames = [scale(read_png(p.read_bytes()), args.width) for p in shots]
    gif = Path(args.out) / "demo.gif"
    gif.write_bytes(make_gif(frames, 320))
    print(f"wrote {len(shots)} screenshots and {gif} ({gif.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
