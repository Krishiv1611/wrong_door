"""E17, the hostile-judge rehearsal, over HTTP against a real server process. Pass or fail, no narration."""
import io
import tempfile
import unittest
from pathlib import Path

from wrongdoor import drillscript


def run_e17(data_dir: Path) -> None:
    """Delegate to the packaged drill runner so CLI and tests share one path."""
    ok = drillscript.run(data_dir, io.StringIO())
    assert ok, "E17 drill did not close"


class E17Http(unittest.TestCase):
    def test_E17_over_http(self):
        from wrongdoor.store import Store, verify_chain

        with tempfile.TemporaryDirectory() as tmp:
            run_e17(Path(tmp) / "data")
            # T01: the whole E17 run, crash included, leaves every event's history chain intact.
            store = Store.open(Path(tmp) / "data" / "wrongdoor.db")
            self.assertEqual([verify_chain(store, e["id"]) for e in store.list_events()], [None, None])


if __name__ == "__main__":
    unittest.main()
