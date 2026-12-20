"""Single-process supervisor: restarts the server when it exits with RESTART_EXIT (75) or a signal."""
from __future__ import annotations

import re
import subprocess
import sys
import time
from typing import List, Optional

RESTART_EXIT = 75
_DESK_RE = re.compile(r"127\.0\.0\.1:(\d+)")


def _replace_port(argv: List[str], port: int) -> List[str]:
    out = list(argv)
    for i, tok in enumerate(out):
        if tok == "--port" and i + 1 < len(out):
            out[i + 1] = str(port)
            return out
        if tok.startswith("--port="):
            out[i] = f"--port={port}"
            return out
    return out + ["--port", str(port)]


def _stop_child(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def run_cmd(cmd: List[str], *, print_banner_once: bool = False) -> int:
    """Run cmd and restart it on exit code 75 or signal death; return any other exit code."""
    banner_printed = False
    bound_port: Optional[int] = None
    cur_cmd = list(cmd)
    while True:
        proc = subprocess.Popen(
            cur_cmd,
            stdout=subprocess.PIPE if print_banner_once else None,
            stderr=None,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        try:
            if print_banner_once and proc.stdout is not None:
                for line in proc.stdout:
                    is_banner = line.startswith(("Desk:", "Phones and tablets on this network:"))
                    if is_banner and bound_port is None and line.startswith("Desk:"):
                        m = _DESK_RE.search(line)
                        if m:
                            bound_port = int(m.group(1))
                            cur_cmd = _replace_port(cur_cmd, bound_port)
                    if is_banner and banner_printed:
                        continue
                    print(line, end="", flush=True)
                proc.stdout.close()
                if bound_port is not None:
                    banner_printed = True
            rc = proc.wait()
        except KeyboardInterrupt:
            _stop_child(proc)
            print("Stopped.", flush=True)
            return 0
        if rc == RESTART_EXIT:
            continue
        if rc < 0:
            time.sleep(0.05)
            continue
        return rc


def run(argv: List[str]) -> int:
    """Start ``python -m wrongdoor serve --child ...`` and supervise restarts."""
    return run_cmd([sys.executable, "-m", "wrongdoor", "serve", "--child", *argv], print_banner_once=True)
