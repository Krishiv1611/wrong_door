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
API_CALL = re.compile(r"""\bapi\("[A-Z]+", ['"`]/api/""")  # desk.js api() sends its path through appUrl()


class BrowserCodeTests(unittest.TestCase):
    def test_no_absolute_app_paths_in_browser_code(self):
        """Every app path in static JS/HTML goes through appUrl() or is relative, so a prefix reaches it."""
        bad = []
        for path in sorted(STATIC.glob("*.js")) + sorted(STATIC.glob("*.html")):
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if ROOT_PATH.search(line) and not API_CALL.search(line):
                    bad.append(f"{path.name}:{n}: {line.strip()}")
        self.assertEqual(bad, [])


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
