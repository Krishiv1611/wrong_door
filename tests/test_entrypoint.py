import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class EntrypointTests(unittest.TestCase):
    def test_version_flag(self):
        out = subprocess.run(
            [sys.executable, "-m", "wrongdoor", "--version"],
            cwd=ROOT, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "wrongdoor 0.1.1")

    def test_old_python_message(self):
        from wrongdoor.__main__ import check_python

        with self.assertRaises(SystemExit) as ctx:
            check_python((3, 9))
        self.assertEqual(ctx.exception.code, 2)

    def test_old_python_message_names_310(self):
        import io
        from contextlib import redirect_stderr

        from wrongdoor.__main__ import check_python

        buf = io.StringIO()
        with redirect_stderr(buf), self.assertRaises(SystemExit):
            check_python((3, 9))
        self.assertIn("Python 3.10", buf.getvalue())

    def test_cli_parses_serve_options(self):
        from wrongdoor.__main__ import build_parser

        args = build_parser().parse_args(["--port", "9100", "--lan", "--data-dir", "x"])
        self.assertEqual((args.port, args.lan, args.data_dir), (9100, True, "x"))
        defaults = build_parser().parse_args([])
        self.assertEqual((defaults.port, defaults.lan), (None, False))

    def test_supported_python_passes(self):
        from wrongdoor.__main__ import check_python

        self.assertIsNone(check_python((3, 10)))

    def test_port_in_use_names_the_port(self):
        import socket
        import tempfile

        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            blocker.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        busy = blocker.getsockname()[1]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                out = subprocess.run(
                    [sys.executable, "-m", "wrongdoor", "--port", str(busy), "--data-dir", tmp],
                    cwd=ROOT, capture_output=True, text=True, timeout=30,
                )
        finally:
            blocker.close()
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn(str(busy), out.stderr)
        self.assertNotIn("I/O operation on closed file", out.stderr)

    def test_drill_command_runs_and_closes(self):
        out = subprocess.run(
            [sys.executable, "-m", "wrongdoor", "drill"],
            cwd=ROOT, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("closed", out.stdout.lower())
        for step in range(1, 9):
            self.assertIn(f"step {step}", out.stdout.lower(), out.stdout)


if __name__ == "__main__":
    unittest.main()
