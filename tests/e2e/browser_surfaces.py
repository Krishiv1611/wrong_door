"""Prepare real loopback pages used by browser accessibility and phone profile checks."""
import re
from urllib.parse import urlencode

from tests.test_drills import A, B, R01_BODY


def demo_surfaces(server):
    _, events = server.call("GET", "/api/events", operator=True)
    event = next(row["id"] for row in events["events"] if row["kind"] == "simulated-incident")
    endpoint = f"/api/events/{event}"
    _, preview = server.call("POST", endpoint + "/preview", R01_BODY, operator=True)
    status, published = server.call("POST", endpoint + "/publish",
                                    {"preview_id": preview["id"], "idem_key": "browser-surfaces"}, operator=True)
    if status != 200 or published.get("kind") != "ok":
        raise AssertionError(f"Browser fixture did not publish: {status} {published}")
    _, wall = server.call("POST", endpoint + "/wall", {}, operator=True)
    door = next(row for row in wall["doors"] if row["door"] == A)
    _, link = server.call("POST", endpoint + "/volunteer-link", {}, operator=True)
    _, sheet = server.call("POST", endpoint + "/sheets", {"door": B}, operator=True)
    sheet_path = sheet["url"].removeprefix(server.base) if server.base else sheet["url"]
    _, printed = server.call("GET", sheet_path, operator=True)
    code = re.search(r'class="sheet-code"[^>]*>([^<]+)', printed.decode()).group(1).strip()
    query = urlencode({"event": event, "door": A, "token": door["token"], "binding": door["binding"]})
    origin = f"http://127.0.0.1:{server.port}"
    return {
        "desk": origin + server.base + "/desk#k=" + server.key,
        "sign": origin + server.base + "/sign#" + query,
        "volunteer": origin + link["url"],
        "ticket": origin + server.base + "/history/ticket",
        "sheet": (sheet["sheet_id"], code),
    }
