"""A scripted door client, shared by the load check (LD01) and the soak (SOAK01). Labelled simulated."""
from __future__ import annotations

import http.client
import json
import time
from typing import Any, Mapping, Optional, Tuple
from urllib.parse import urlsplit


def receipt_verdict(status: int, body: object, card: Mapping[str, Any]) -> str:
    """Validate a receipt HTTP reply against the card it acknowledges and return its verdict string."""
    if status != 200 or not isinstance(body, dict):
        eid = body.get("error_id") if isinstance(body, dict) else None
        suffix = f" (error_id={str(eid)[:16]})" if eid else ""
        raise RuntimeError(f"unconfirmed receipt HTTP {status}{suffix}")
    if body.get("epoch") != card["epoch"] or body.get("door_rev") != card["door_rev"]:
        raise RuntimeError("receipt does not identify this update")
    verdict = body.get("verdict")
    if not isinstance(verdict, str) or not verdict:
        raise RuntimeError("missing receipt verdict")
    return verdict


class HeadlessDoor:
    """Polls one door's card like a sign would, and reports it. Every request is a real HTTP call."""

    def __init__(self, base_url: str, event_id: str, door: str, token: str, binding: str):
        parts = urlsplit(base_url)
        self.host, self.port = parts.hostname or "127.0.0.1", parts.port or 80
        self.event_id, self.door, self.token, self.binding = event_id, door, token, binding
        self.actor = f"simulated-door:{door}"
        self.last_door_rev: Optional[int] = None

    def _call(self, method: str, path: str, body: Optional[dict] = None, headers: Optional[dict] = None):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=10)
        try:
            hdrs = {"Host": f"127.0.0.1:{self.port}", "Content-Type": "application/json"}
            hdrs.update(headers or {})
            conn.request(method, path, json.dumps(body) if body is not None else None, hdrs)
            resp = conn.getresponse()
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else None)
        finally:
            conn.close()

    def poll_cycle(self) -> Tuple[float, float, int]:
        """Fetch the card, then post its receipt. Returns (get_s, cycle_s, door_rev); raises on any error."""
        base = f"/api/doors/{self.event_id}/{self.door}"
        start = time.perf_counter()
        status, card = self._call("GET", f"{base}/card?binding={self.binding}&token={self.token}")
        get_s = time.perf_counter() - start
        if status != 200:
            eid = card.get("error_id") if isinstance(card, dict) else None
            suffix = f" (error_id={str(eid)[:16]})" if eid else ""
            raise RuntimeError(f"{self.door}: card returned {status}{suffix}")
        receipt = {k: card[k] for k in ("epoch", "serve_seq", "door_rev", "fingerprint")}
        receipt["binding"] = self.binding
        status, rbody = self._call("POST", f"{base}/receipt", receipt, {"X-Door-Token": self.token})
        cycle_s = time.perf_counter() - start
        verdict = receipt_verdict(status, rbody, card)
        if verdict != "counted":
            raise RuntimeError(f"{self.door}: receipt verdict {verdict}")
        self.last_door_rev = card["door_rev"]
        return get_s, cycle_s, card["door_rev"]

    def poll_once(self) -> float:
        """Fetch the card, then post its receipt. Returns the card latency in seconds; raises on any error."""
        get_s, _, _ = self.poll_cycle()
        return get_s
