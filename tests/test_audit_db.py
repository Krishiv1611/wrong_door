"""P2.1: tools/audit_db.py checks a Wrong Door database without importing Wrong Door. Each test failed first."""
import ast
import io
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from wrongdoor import drillscript

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "audit_db.py"


def audit(db, *extra):
    proc = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), str(db), *extra],
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    return proc.returncode, proc.stdout + proc.stderr


class AuditDbTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        data = Path(cls.tmp.name) / "drill"
        assert drillscript.run(data, io.StringIO())  # a real incident: E17 end to end, with a restart
        cls.clean = data / "wrongdoor.db"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def copy(self, name):
        dst = Path(self.tmp.name) / name
        src = sqlite3.connect(self.clean)
        out = sqlite3.connect(dst)
        src.backup(out)
        src.close()
        out.close()
        return dst

    def test_clean_drill_db_passes(self):
        code, out = audit(self.clean)
        self.assertEqual(code, 0, out)
        self.assertIn("chain ok", out)
        self.assertIn("schedule rules ok", out)

    def test_one_byte_tamper_named_in_each_table(self):
        for table, column in (("revisions", "reason"), ("receipts", "verdict"), ("sheet_events", "action"),
                              ("screen_states", "state")):
            db = self.copy(f"tamper-{table}.db")
            if table == "screen_states":  # the drill never marks a screen off; add one real row first
                from wrongdoor import delivery
                from wrongdoor.store import Store
                store = Store.open(db, durable=False)
                ev = store.list_events()[0]["id"]
                delivery.confirm_screen_off(store, ev, "UD2.218A", "desk")
                self.assertEqual(audit(db)[0], 0)
            conn = sqlite3.connect(db)
            row = conn.execute(f"SELECT rowid, {column}, chain_seq FROM {table} ORDER BY chain_seq LIMIT 1").fetchone()
            self.assertIsNotNone(row, f"the drill wrote no {table} rows")
            value = str(row[1])
            conn.execute(f"UPDATE {table} SET {column}=? WHERE rowid=?", (value[:-1] + chr(ord(value[-1]) ^ 1), row[0]))
            conn.commit()
            conn.close()
            code, out = audit(db)
            self.assertEqual(code, 1, out)
            self.assertIn(table, out)
            self.assertIn(f"chain_seq {row[2]}", out)

    def test_deleted_last_row_caught(self):
        db = self.copy("deleted.db")
        conn = sqlite3.connect(db)
        last = max((conn.execute(f"SELECT MAX(chain_seq) FROM {t}").fetchone()[0] or 0, t)
                   for t in ("revisions", "receipts", "sheet_events", "screen_states"))
        conn.execute(f"DELETE FROM {last[1]} WHERE chain_seq=?", (last[0],))
        conn.commit()
        conn.close()
        code, out = audit(db)
        self.assertEqual(code, 1, out)
        self.assertIn("chain_heads", out)

    def test_double_booked_snapshot_caught(self):
        db = self.copy("double.db")
        conn = sqlite3.connect(db)
        number, snap = conn.execute("SELECT number, snapshot FROM revisions ORDER BY number DESC LIMIT 1").fetchone()
        data = json.loads(snap)
        live = [s for s in data["sessions"] if s["status"] != "removed"]
        live[1]["room"], live[1]["start"], live[1]["end"] = live[0]["room"], live[0]["start"], live[0]["end"]
        conn.execute("UPDATE revisions SET snapshot=? WHERE number=?",
                     (json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False), number))
        conn.commit()
        conn.close()
        code, out = audit(db)
        self.assertEqual(code, 1, out)
        self.assertIn("overlap", out)

    def test_audit_accepts_hostile_filenames(self):
        for name in ("a b.db", "hash#name.db", "a%20b.db", "ünï.db"):
            with self.subTest(name=name), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                dst = Path(folder) / name
                shutil.copy2(self.clean, dst)
                before_bytes = dst.read_bytes()
                before_names = sorted(p.name for p in Path(folder).iterdir())
                code, out = audit(dst)
                self.assertEqual(code, 0, out)
                self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), before_names)
                self.assertEqual(dst.read_bytes(), before_bytes)

    def test_unreadable_file_exit_2(self):
        bad = Path(self.tmp.name) / "not-a-db.db"
        bad.write_bytes(b"this is not sqlite")
        self.assertEqual(audit(bad)[0], 2)
        self.assertEqual(audit(Path(self.tmp.name) / "missing.db")[0], 2)

    def test_auditor_imports_nothing_from_wrongdoor(self):
        tree = ast.parse(TOOL.read_text(encoding="utf-8"))
        names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        names |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertTrue(names <= set(sys.stdlib_module_names) | {"__future__"}, names)
        self.assertNotIn("wrongdoor", names)

    def test_auditor_runs_from_an_empty_folder(self):
        with tempfile.TemporaryDirectory() as alone:
            shutil.copy(TOOL, alone)
            proc = subprocess.run([sys.executable, "-I", str(Path(alone) / "audit_db.py"), str(self.clean)],
                                  capture_output=True, text=True, cwd=alone, timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


class TamperDemoTests(unittest.TestCase):
    """The desk's "Try to break the history": a copy is changed by one byte and the auditor names the row."""

    def setUp(self):
        from tests.webtest import LiveServer
        from wrongdoor.web import ensure_sandbox
        self.live = LiveServer()
        self.ev = ensure_sandbox(self.live.store)

    def tearDown(self):
        self.live.close()

    def test_tamper_demo_names_the_row_and_leaves_the_real_db_alone(self):
        status, res = self.live.json("POST", f"/api/events/{self.ev}/tamper-demo", {},
                                     headers=self.live.operator_headers())
        self.assertEqual(status, 200, res)
        self.assertEqual(res["exit_code"], 1)
        self.assertIn(f"{res['table']} chain_seq {res['chain_seq']}", res["report"])
        self.assertNotEqual(res["before"], res["after"])
        self.assertEqual(audit(self.live.store.path)[0], 0)  # the live database is untouched

    def test_tamper_demo_refused_for_a_real_event(self):
        from wrongdoor.fixtures import load_sample
        sample, now = load_sample()
        ev = self.live.store.create_event("live", sample, None, name="Real")
        status, _ = self.live.json("POST", f"/api/events/{ev}/tamper-demo", {}, headers=self.live.operator_headers())
        self.assertEqual(status, 409)


if __name__ == "__main__":
    unittest.main()


class AnchorTests(unittest.TestCase):
    """Q3: a keyed checkpoint catches the full-chain rewrite that docs/THREATS.md says the chain alone cannot."""

    def test_full_chain_rewrite_is_caught_by_anchor(self):
        import hashlib
        from tools import audit_db
        from wrongdoor import anchor
        from wrongdoor.store import Store
        from wrongdoor.web import ensure_sandbox

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db = Path(tmp) / "wrongdoor.db"
            store = Store.open(db)
            ev = ensure_sandbox(store)
            token = anchor.token(store, ev)
            store.close()
            self.assertRegex(token, r"^\d+:[0-9a-f]{16}$")
            key = Path(tmp) / anchor.KEY_FILE
            self.assertEqual(audit_db.check_anchor(db, ev, token, key)[0], 0)
            # The attack: change the first history row, then recompute every hash after it and the chain head.
            con = sqlite3.connect(db)
            con.row_factory = sqlite3.Row
            rows = sorted(((r["chain_seq"], t, dict(r)) for t in audit_db.CHAINED
                           for r in con.execute(f"SELECT rowid AS rid, * FROM {t} WHERE event_id=?", (ev,))),
                          key=lambda x: x[0])
            prev = audit_db.ZERO
            for i, (seq, table, row) in enumerate(rows):
                rid = row.pop("rid")
                if i == 0:
                    con.execute(f"UPDATE {table} SET reason=? WHERE rowid=?", ("rewritten", rid))
                    row["reason"] = "rewritten"
                row["prev_hash"] = prev
                digest = hashlib.sha256((prev + audit_db.canonical(audit_db.row_body(table, row))).encode()).hexdigest()
                con.execute(f"UPDATE {table} SET prev_hash=?, row_hash=? WHERE rowid=?", (prev, digest, rid))
                prev = digest
            con.execute("UPDATE chain_heads SET last_hash=? WHERE event_id=?", (prev, ev))
            con.commit()
            con.close()
            code, lines = audit_db.audit(str(db), ev)
            self.assertEqual(code, 0, lines)  # the limit THREATS.md states: the chain alone does not see this
            code, lines = audit_db.check_anchor(db, ev, token, key)
            self.assertEqual(code, 1, lines)
            self.assertIn("ANCHOR MISMATCH", lines[0])

    def test_anchor_cli_needs_event_and_key(self):
        done = subprocess.run([sys.executable, str(ROOT / "tools" / "audit_db.py"), "x.db", "--anchor", "1:ab"],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)


class AuditCopyRouteTests(unittest.TestCase):
    """H1: a judge can run the independent auditor on a copy of the live history from the desk."""

    def test_audit_route_runs_the_independent_auditor_on_a_copy(self):
        from wrongdoor.store import Store
        from wrongdoor.web import App, ensure_sandbox

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            store = Store.open(Path(tmp) / "wrongdoor.db")
            try:
                ev = ensure_sandbox(store)
                app = App(store, False)
                app.set_port(8000)
                hdr = {"Host": "127.0.0.1:8000", "X-Operator-Key": app.operator_key, "Content-Type": "application/json"}
                resp = app.dispatch("POST", f"/api/events/{ev}/audit", hdr, b"{}", "127.0.0.1")
                body = json.loads(resp.body)
                self.assertEqual((resp.status, body["exit_code"]), (200, 0), body)
                self.assertIn("RESULT: ok", body["report"])
                self.assertEqual(app.dispatch("POST", f"/api/events/{ev}/audit", {"Host": "127.0.0.1:8000"}, b"{}",
                                              "127.0.0.1").status, 403)  # desk key required
            finally:
                store.close()
