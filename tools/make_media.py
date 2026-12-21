"""Regenerate the README's screenshots from the real app: python tools/make_media.py (development only).

It runs the scripted drill up to step 6 (update 3 published, the old sheet S-UD2.218A-2-01 still up), then
photographs the desk at laptop and phone widths and door UD2.218A's sign. Needs Playwright with Chromium
(requirements-dev.txt). The images show the app as it is at the commit they were made from.
"""
import io
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wrongdoor.drillscript import B, _Drill, _Server  # noqa: E402

OUTPUTS = ("docs/img/desk-1366.png", "docs/img/desk-390.png", "docs/img/door-b-update-3.png")


def main() -> int:
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        srv = _Server(Path(tmp) / "data", port=0)
        try:
            drill = _Drill(srv, io.StringIO(), None)
            drill.steps_1_to_4()
            drill.steps_5_and_6()
            base = f"http://127.0.0.1:{srv.port}"
            door = drill.doors[B]
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                page = browser.new_page(viewport={"width": 1366, "height": 768})
                page.goto(f"{base}/desk#k={srv.key}")
                # The script pauses door B by not reporting, so the guided drill never records step 2; hide it.
                page.get_by_role("button", name="Hide").click()
                page.locator("#doors tr", has_text=B).get_by_role("button", name=B).click()
                time.sleep(3)
                page.evaluate("window.scrollTo(0, 0)")
                page.screenshot(path=str(ROOT / OUTPUTS[0]))
                page.set_viewport_size({"width": 390, "height": 844})
                time.sleep(1)
                page.evaluate("window.scrollTo(0, 0)")
                page.screenshot(path=str(ROOT / OUTPUTS[1]))
                sign = browser.new_page(viewport={"width": 800, "height": 600})
                sign.goto(f"{base}/sign#event={drill.ev}&door={B}&binding={door['binding']}&token={door['token']}")
                time.sleep(3)
                sign.screenshot(path=str(ROOT / OUTPUTS[2]))
                browser.close()
        finally:
            srv.stop()
    for out in OUTPUTS:
        print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
