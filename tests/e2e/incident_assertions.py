"""Compare the same four E17 checkpoints on the desk, browser demo and replay."""
import re

from wrongdoor.drillscript import B, R01_BODY

SHEET = "S-UD2.218A-2-01"
EXPECTED = ((2, 1, (), False), (3, 1, (SHEET,), False), (3, 3, (SHEET,), False), (3, 3, (), True))


def observed(state: dict) -> tuple:
    room = next(door for door in state["doors"] if door["door"] == B)
    return state["head"], room["screen"]["last_update"], tuple(room["paper"]["stale"]), state["closed"]


class IncidentRecord:
    def __init__(self, page):
        self.page = page
        self.checkpoints = []
        self.sheet = None
        self.refusal = None
        status, preview = self.call("preview", R01_BODY)
        if status != 200:
            raise AssertionError(f"Could not create the negative-control preview: HTTP {status}")
        self.preview = preview["id"]

    def call(self, action, payload=None):
        return self.page.evaluate(
            """async ([action, payload]) => {
              const event = encodeURIComponent(sessionStorage.getItem("wd-event"));
              const headers = {"X-Operator-Key": sessionStorage.getItem("wd-key")};
              if (payload !== null) headers["Content-Type"] = "application/json";
              const path = new URL(`api/events/${event}/${action}`, location.href);
              const response = await fetch(path, {
                method: payload === null ? "GET" : "POST", headers,
                body: payload === null ? null : JSON.stringify(payload)
              });
              return [response.status, await response.json()];
            }""",
            [action, payload],
        )

    def checkpoint(self):
        status, state = self.call("state")
        if status != 200:
            raise AssertionError(f"Could not read an incident checkpoint: HTTP {status}")
        self.checkpoints.append(observed(state))

    def printed(self, page):
        sheet_id = page.locator(".sheet-id").first.inner_text()
        meta = page.locator(".sheet-footer .meta").first.inner_text()
        update = re.match(r"Update (\d+)\b", meta)
        if update is None:
            raise AssertionError("Print sheet does not show an update.")
        self.sheet = (sheet_id, int(update[1]))

    def retry_stale_preview(self):
        status, response = self.call("publish", {"preview_id": self.preview, "idem_key": "parity-stale-preview"})
        self.refusal = (status, response.get("kind"))

    def assert_expected(self, test):
        test.assertEqual(tuple(self.checkpoints), EXPECTED)
        test.assertEqual(self.sheet, (SHEET, 2))
        test.assertEqual(self.refusal, (409, "conflict"))


def replay_checkpoints(trace):
    steps = trace["branches"]["reconnect_first"]["steps"]
    records = []
    for index in (3, 5, 6, 7):
        step = steps[index]
        room = step["doors"][B]
        records.append((step["published_rev"], room["reported_rev"], tuple(room["paper_stale"]), step["closed"]))
    return tuple(records)


def first_difference(surfaces):
    for name, observations in surfaces.items():
        if len(observations) != len(EXPECTED):
            return f"{name}: expected four checkpoints, observed {len(observations)}"
        for index, (actual, expected) in enumerate(zip(observations, EXPECTED), start=1):
            for label, got, want in zip(("head", "Door B report", "stale sheets", "closed"), actual, expected):
                if got != want:
                    return f"{name} checkpoint {index}, {label}: {got!r}, expected {want!r}"
    return None
