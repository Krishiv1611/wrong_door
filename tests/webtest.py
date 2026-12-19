"""Run a real Wrong Door server in a thread for HTTP tests."""
from __future__ import annotations

import http.client
import json
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from wrongdoor.store import Store
from wrongdoor.web import make_server


class LiveServer:
    def __init__(self, extra_routes=(), store: Optional[Store] = None):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = store or Store.open(Path(self._tmp.name) / "data" / "wrongdoor.db", durable=False)
        self.server = make_server(self.store, 0, False, extra_routes=extra_routes)
        self.port = self.server.server_address[1]
        self.app = self.server.app
        self._thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._tmp.cleanup()

    def request(self, method: str, path: str, body: Any = None, headers: Optional[Dict[str, str]] = None,
                host: Optional[str] = None, raw: Optional[bytes] = None,
                timeout: float = 10) -> Tuple[int, bytes, Dict[str, str]]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            hdrs = {"Host": host or f"127.0.0.1:{self.port}"}
            data = raw
            if body is not None:
                data = json.dumps(body).encode("utf-8")
                hdrs["Content-Type"] = "application/json"
            hdrs.update(headers or {})
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for k, v in hdrs.items():
                conn.putheader(k, v)
            if data is not None:
                conn.putheader("Content-Length", str(len(data)))
            conn.endheaders(data)
            resp = conn.getresponse()
            out = resp.read()
            return (resp.status, out, {k.lower(): v for k, v in resp.getheaders()})
        finally:
            conn.close()

    def json(self, method: str, path: str, body: Any = None, **kw) -> Tuple[int, Any]:
        status, out, _ = self.request(method, path, body, **kw)
        return status, (json.loads(out) if out else None)

    def operator_headers(self) -> Dict[str, str]:
        return {"X-Operator-Key": self.app.operator_key, "Origin": f"http://127.0.0.1:{self.port}"}
