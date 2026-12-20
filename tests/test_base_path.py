"""B1: the app works under a path prefix (the live demo runs at /wrong_door/live/ on GitHub Pages)."""
import re
import tempfile
import unittest
from pathlib import Path

from wrongdoor.store import Store
from wrongdoor.web import App, ensure_sandbox

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "wrongdoor" / "static"
HOST = {"Host": "127.0.0.1:8000"}
ROOT_PATH = re.compile(r"""(?<![\w.(])['"`]/[A-Za-z]|(?<!appUrl)\(['"`]/[A-Za-z]""")  # a quoted root-relative path
API_CALL = re.compile(r"""\bapi\(\s*"[A-Z]+"\s*,\s*['"`](/api/)""")  # desk-api.js uses appUrl()


def find_bad_paths(name: str, text: str) -> list[str]:
    """Return lines with root-relative app paths not passed through appUrl() or api()."""
    allowed_slashes = {m.start(1) for m in API_CALL.finditer(text)}
    lines = text.splitlines()
    bad = []
    for m in ROOT_PATH.finditer(text):
        slash = m.end() - 2
        if slash in allowed_slashes:
            continue
        line_no = text.count("\n", 0, slash) + 1
        bad.append(f"{name}:{line_no}: {lines[line_no - 1].strip()}")
    return bad


class BrowserCodeTests(unittest.TestCase):
    def test_no_absolute_app_paths_in_browser_code(self):
        """Every app path in static JS/HTML goes through appUrl() or is relative, so a prefix reaches it."""
        bad = []
        for path in sorted(STATIC.glob("*.js")) + sorted(STATIC.glob("*.html")):
            bad.extend(find_bad_paths(path.name, path.read_text(encoding="utf-8")))
        self.assertEqual(bad, [])

    def test_path_checker_handles_multiline_api_and_flags_bare_fetch(self):
        ok_sample = 'api(\n  "POST",\n  `/api/events/${id}/sheets`,\n  {},\n);'
        self.assertEqual(find_bad_paths("ok.js", ok_sample), [])
        bad_sample = 'api("GET", "/api/ok"); fetch("/api/x");'
        hits = find_bad_paths("bad.js", bad_sample)
        self.assertEqual(len(hits), 1)
        self.assertIn("/api/x", hits[0])


class PrefixDispatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store.open(Path(self.tmp.name) / "wd.db")
        self.ev = ensure_sandbox(self.store)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def app(self, base_path=""):
        app = App(self.store, False, base_path=base_path)
        app.set_port(8000)
        return app

    def get(self, app, target):
        return app.dispatch("GET", target, HOST, b"", "127.0.0.1")

    def test_prefix_is_stripped_and_required(self):
        app = self.app("/wd")
        self.assertEqual(self.get(app, "/wd/api/health").status, 200)
        self.assertEqual(self.get(app, "/wd/static/base.js").status, 200)
        for module in ("desk-api", "desk-incident", "desk-plan", "desk-sheets", "desk-tools"):
            self.assertEqual(self.get(app, f"/wd/static/{module}.js").status, 200, module)
        self.assertEqual(self.get(app, "/wd/desk").status, 200)
        self.assertEqual(self.get(app, "/api/health").status, 404)
        self.assertEqual(self.get(app, "/wdx/api/health").status, 404)

    def test_server_links_carry_the_prefix(self):
        app = self.app("/wd")
        page = self.get(app, f"/wd/find?e={self.ev}&q=Go").body.decode("utf-8")
        self.assertIn('href="/wd/static/styles.css"', page)
        self.assertIn('action="/wd/find"', page)
        self.assertIn('href="/wd/t/', page)
        self.assertNotRegex(page, r'(href|src|action)="/(?!wd/)')

    def test_root_is_unchanged(self):
        root, prefixed = self.app(), self.app("/wd")
        page = self.get(root, f"/find?e={self.ev}&q=Go").body.decode("utf-8")
        self.assertIn('href="/static/styles.css"', page)
        self.assertEqual(self.get(root, "/api/health").body, self.get(prefixed, "/wd/api/health").body)
        self.assertEqual(self.get(root, "/static/base.js").status, 200)

    def test_normalize_base_path_rejects_dot_segments(self):
        """T4: '.' and '..' path segments must be refused by normalize_base_path."""
        from wrongdoor.web import normalize_base_path

        for bad in (".", "..", "/a/../b", "/./wd", "/wd/.."):
            with self.assertRaises(ValueError, msg=bad):
                normalize_base_path(bad)
        self.assertEqual(normalize_base_path("/wrong_door/live/"), "/wrong_door/live")

    def test_prefixed_upload_uses_route_max_body(self):
        """T4: _dispatch strips base_path before looking up route.max_body for uploads (>64 KiB)."""
        import http.client
        import threading
        from wrongdoor.web import make_server

        server = make_server(self.store, 0, False, base_path="/wd")
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            body = b"x" * 100_000
            conn.request("POST", "/wd/api/events/import", body, {
                "Host": f"127.0.0.1:{port}",
                "Content-Type": "multipart/form-data; boundary=x",
            })
            resp = conn.getresponse()
            resp.read()
            conn.close()
            self.assertNotEqual(resp.status, 413, "prefixed import upload hit JSON_CAP instead of route.max_body")
            self.assertEqual(resp.status, 403)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
