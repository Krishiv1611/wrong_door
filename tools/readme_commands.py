"""List or run the commands a judge is told to type in README.md's "Judging in five minutes" section.

    python tools/readme_commands.py list
    python tools/readme_commands.py run      # runs each one from this checkout; exit 1 on the first failure

`git clone` and `cd` are skipped (the checkout already exists); `python -m wrongdoor` (the server) is started,
probed at /api/health and stopped. CI runs this on Linux, Windows and macOS so the README is tested as written.
"""
from __future__ import annotations

import re
import shlex
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parents[1]
SKIP = ("git clone", "cd ")


def commands(readme: Path = ROOT / "README.md") -> List[str]:
    """Every line of the fenced powershell blocks in the 'Judging in five minutes' section, in order."""
    text = readme.read_text(encoding="utf-8")
    start = text.index("## Judging in five minutes")
    end = text.index("\n## ", start + 1)
    blocks = re.findall(r"```powershell\n(.*?)```", text[start:end], re.S)
    return [ln.strip() for b in blocks for ln in b.splitlines() if ln.strip() and not ln.strip().startswith(SKIP)]


def _serve_and_probe() -> int:
    proc = subprocess.Popen([sys.executable, "-m", "wrongdoor", "--port", "0"],  # default data dir, as a judge
                            cwd=ROOT, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        m = re.search(r"127\.0\.0\.1:(\d+)", proc.stdout.readline())
        if not m:
            return 1
        for _ in range(100):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{m.group(1)}/api/health", timeout=2) as r:
                    return 0 if r.status == 200 else 1
            except OSError:
                time.sleep(0.1)
        return 1
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def run() -> int:
    for cmd in commands():
        started = time.monotonic()
        argv = shlex.split(cmd)
        if argv[0] == "python":
            argv[0] = sys.executable
        if argv[1:] == ["-m", "wrongdoor"]:
            rc = _serve_and_probe()
        else:
            rc = subprocess.call(argv, cwd=ROOT)
            if "--unsafe" in argv and rc == 3:
                rc = 0  # a planted bug that was caught is the documented, expected outcome
        print(f"{'ok  ' if rc == 0 else 'FAIL'} {time.monotonic() - started:6.1f} s  {cmd}", flush=True)
        if rc != 0:
            return 1
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["list"]:
        print("\n".join(commands()))
        raise SystemExit(0)
    if sys.argv[1:] == ["run"]:
        raise SystemExit(run())
    print(__doc__, file=sys.stderr)
    raise SystemExit(2)
