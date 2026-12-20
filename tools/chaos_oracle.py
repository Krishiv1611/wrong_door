"""Replay durable door and sheet observations into the independent delivery oracle."""
import sqlite3
from contextlib import closing

from tools.oracle import Oracle


class ChaosOracle:
    def __init__(self, database, event, bindings):
        self.uri = database.resolve().as_uri() + "?mode=ro"
        self.event = event
        self.oracle = Oracle({door: True for door in bindings}, epoch="")
        for door, binding in bindings.items():
            self.oracle.on_rebind(door, binding["binding"], "wall")
        self.receipt_cursor = 0
        self.sheet_cursor = 0
        self.comparisons = 0
        self.disagreements = []

    def start_epoch(self, epoch):
        self.oracle.on_restart(epoch)

    def read_facts(self):
        with closing(sqlite3.connect(self.uri, uri=True)) as con:
            con.row_factory = sqlite3.Row
            con.execute("BEGIN")
            for row in con.execute(
                "SELECT r.*, i.issued_mono, i.day, i.door AS issued_door, i.door_rev AS issued_rev, "
                "i.fingerprint AS issued_fingerprint "
                "FROM receipts r LEFT JOIN issued_cards i USING(binding_id, epoch, serve_seq) "
                "WHERE r.event_id=? AND r.id>? ORDER BY r.id", (self.event, self.receipt_cursor),
            ):
                self.receipt_cursor = row["id"]
                self.check_receipt(row)
            for row in con.execute(
                "SELECT se.id, se.action, s.sheet_id, s.door, s.door_rev, s.day "
                "FROM sheet_events se JOIN sheets s USING(event_id, sheet_id) "
                "WHERE se.event_id=? AND se.id>? AND se.verdict='recorded' ORDER BY se.id",
                (self.event, self.sheet_cursor),
            ):
                self.sheet_cursor = row["id"]
                self.oracle.on_sheet(row["sheet_id"], row["door"], row["door_rev"], row["action"], True, row["day"])

    def check_receipt(self, row):
        when = row["arrival_mono"]
        if row["issued_mono"] is not None:
            self.oracle.on_issue(row["issued_door"], row["binding_id"], row["epoch"], row["serve_seq"],
                                 row["issued_rev"], row["issued_mono"], row["day"])
        predicted = self.oracle.on_receipt(row["door"], row["binding_id"], row["epoch"], row["serve_seq"],
                                           row["door_rev"], row["issued_fingerprint"] == row["fingerprint"], when)
        self.compare(f"{row['door']} receipt {row['serve_seq']} at {when:.3f}", row["verdict"] == "counted", predicted)

    def compare(self, what, desk, *expected):
        self.comparisons += 1
        if desk not in expected:
            self.disagreements.append(f"{what}: server={desk!r}, oracle={expected!r}")

    def check_state(self, state, before, after):
        initial_disagreements = len(self.disagreements)
        self.read_facts()
        self.oracle.on_day(state["event_day"])
        self.oracle.on_publish({d["door"]: d["required_rev"] for d in state["doors"]})
        self.compare(f"closed, head {state['head']} at {before:.3f}..{after:.3f}", state["closed"],
                     self.oracle.closed(before), self.oracle.closed(after))
        self.compare(f"stale sheets, head {state['head']}", {s for d in state["doors"] for s in d["paper"]["stale"]},
                     self.oracle.stale())
        for row in state["doors"]:
            door = row["door"]
            self.compare(f"{door} screen at {before:.3f}..{after:.3f}", row["screen"]["kind"],
                         self.oracle.state(door, before), self.oracle.state(door, after))
            self.compare(f"{door} covered at {before:.3f}..{after:.3f}", row["covered"],
                         self.oracle.covered(door, before), self.oracle.covered(door, after))
        return len(self.disagreements) == initial_disagreements
