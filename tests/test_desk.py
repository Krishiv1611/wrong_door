"""Desk state API, UI wording (W01) and the demand breakpoints (spec §2)."""
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

from tests.scenarios import A, GO
from tests.webtest import LiveServer
from wrongdoor.delivery import SCREEN_KINDS
from wrongdoor.fixtures import load_sample

STATIC = Path(__file__).resolve().parent.parent / "wrongdoor" / "static"
UI_FILES = ["desk.html", "desk.js", "sign.html", "sign.js", "wall.html", "volunteer.html", "volunteer.js",
            "drill.js", "pair.html"]
BANNED = ["door_rev", "epoch", "serve_seq", "ledger", "binding", "fingerprint"]


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        for name, value in attrs:
            if name in ("title", "aria-label", "placeholder", "alt") and value:
                self.parts.append(value)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def visible_text(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".html":
        parser = _Text()
        parser.feed(text)
        scripts = re.findall(r"<script[^>]*>(.*?)</script>", text, re.S)
        return " ".join(parser.parts) + " " + " ".join(prose_literals(s) for s in scripts)
    return prose_literals(text)


def prose_literals(js: str) -> str:
    """String and template literals that read as prose (contain a space): the text users can see."""
    literals = re.findall(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'|`((?:[^`\\]|\\.)*)`', js)
    found = [next(p for p in groups if p) for groups in literals if any(groups)]
    # Interpolations (${...}) are code, not text: drop them before judging what a person reads.
    found = [re.sub(r"\$\{(?:[^{}]|\{[^{}]*\})*\}", " ", lit) for lit in found]
    return " ".join(lit for lit in found if " " in lit.strip())


class DeskTests(unittest.TestCase):
    def setUp(self):
        self.live = LiveServer()
        sample, now = load_sample()
        self.event = self.live.store.create_event("simulated-incident", sample, now,
                                                  name="FOSDEM 2025 (real schedule)")
        self.hdr = self.live.operator_headers()

    def tearDown(self):
        self.live.close()

    def test_state_wording_keys(self):
        status, state = self.live.json("GET", f"/api/events/{self.event}/state", headers=self.hdr)
        self.assertEqual(status, 200)
        self.assertEqual(state["head"], 1)
        self.assertEqual([d["door"] for d in state["doors"]], ["UA2.220", "UB5.132", "UD2.120", "UD2.218A"])
        for d in state["doors"]:
            self.assertIn(d["screen"]["kind"], SCREEN_KINDS)
            self.assertEqual(d["paper"]["kind"], "none")
        self.assertEqual(state["replay_now"], "2025-02-01T10:20:00+01:00")
        self.assertIn("simulated", state["labels"]["scenario"])

    def test_state_needs_operator(self):
        self.assertEqual(self.live.json("GET", f"/api/events/{self.event}/state")[0], 403)

    def test_W01_no_internal_terms(self):
        hits = []
        for name in UI_FILES:
            text = visible_text(STATIC / name)
            hits += [f"{name}: {word}" for word in BANNED if word in text.lower()]
        self.assertEqual(hits, [])
        status, body, _ = self.live.request("GET", "/desk")
        self.assertEqual(status, 200)
        self.assertIn(b"static/desk.js", body)

    def test_W01_detects_a_banned_word(self):
        self.assertIn("binding", prose_literals('el.textContent = "Wrong binding here";'))
        self.assertNotIn("binding", prose_literals('params.get("binding")'))
        self.assertNotIn("binding", prose_literals("`Door ${d.binding} here`"))
        self.assertIn("binding", prose_literals("`Your binding ${x}`"))

    def test_breakpoints_api(self):
        expected = {292: 1, 293: 2, 306: 2, 307: 3, 363: 3, 364: "impossible"}
        for demand, want in expected.items():
            body = {"closures": [{"room": A, "start": "2025-02-01T10:30:00+01:00",
                                  "end": "2025-02-01T11:00:00+01:00"}], "demands": {GO: demand}}
            status, prev = self.live.json("POST", f"/api/events/{self.event}/preview", body, headers=self.hdr)
            self.assertEqual(status, 200)
            got = prev["outcome"]["kind"] if want == "impossible" else len(prev["outcome"]["moves"])
            self.assertEqual(got, want, f"Go at {demand}")

    def test_event_list_and_clock(self):
        status, events = self.live.json("GET", "/api/events", headers=self.hdr)
        self.assertEqual((status, events["events"][0]["id"]), (200, self.event))
        status, clock = self.live.json("POST", f"/api/events/{self.event}/clock", {"advance_minutes": 7},
                                       headers=self.hdr)
        self.assertEqual((status, clock["replay_now"]), (200, "2025-02-01T10:27:00+01:00"))

    def test_no_mark_button_on_desk(self):
        """T1: no button on the desk starts with 'Mark'; desk sheet form reads as a history report."""
        html = (STATIC / "desk.html").read_text(encoding="utf-8")
        buttons = [re.sub(r"<[^>]+>", "", m).strip() for m in re.findall(r"<button\b[^>]*>(.*?)</button>", html, re.S)]
        js = "\n".join(p.read_text(encoding="utf-8") for p in sorted(STATIC.glob("desk*.js")))
        buttons += re.findall(r'Btn\.textContent\s*=\s*(?:[^;"\n]*\?\s*)?"([^"]+)"', js)
        self.assertFalse([b for b in buttons if b.lower().startswith("mark")], buttons)
        self.assertIn("Record: sheet taken down", buttons)
        self.assertIn("Why the desk is recording this without the sheet's code (kept in the history)", html)
        self.assertIn("without a check code", js)

    def test_desk_sheet_removal_shows_actor_and_reason_in_report(self):
        """T1: report.html and sheet_history keep actor=desk and reason when recorded without a code."""
        from wrongdoor import delivery

        _, prev = self.live.json("POST", f"/api/events/{self.event}/preview", {
            "closures": [{"room": A, "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T11:00:00+01:00"}],
            "demands": {},
        }, headers=self.hdr)
        st, _ = self.live.json("POST", f"/api/events/{self.event}/publish",
                               {"preview_id": prev["id"], "idem_key": "t1-r2"}, headers=self.hdr)
        self.assertEqual(st, 200)
        st, created = self.live.json("POST", f"/api/events/{self.event}/sheets", {"door": "UD2.218A"}, headers=self.hdr)
        self.assertEqual(st, 200)
        sid = created["sheet_id"]
        st, _ = self.live.json("POST", f"/api/events/{self.event}/sheets/{sid}/events",
                               {"action": "posted", "reason": "Taped up", "idem_key": "p1"}, headers=self.hdr)
        self.assertEqual(st, 200)
        st, _ = self.live.json("POST", f"/api/events/{self.event}/sheets/{sid}/events",
                               {"action": "removed", "reason": "Lost paper code", "idem_key": "r1",
                                "expected_version": 1}, headers=self.hdr)
        self.assertEqual(st, 200)
        status, body, _ = self.live.request("GET", f"/report/{self.event}", headers=self.hdr)
        self.assertEqual(status, 200)
        report_html = body.decode("utf-8")
        self.assertIn("recorded at the desk without code: Lost paper code (desk,", report_html)
        hist = delivery.sheet_history(self.live.store, self.event, sid)
        self.assertEqual((hist[-1]["actor"], hist[-1]["reason"]), ("desk", "Lost paper code"))


if __name__ == "__main__":
    unittest.main()
