"""Build a clean, unpack-and-run release archive dist/wrong-door-<version>.zip (E5).

Uses only Python's standard library. Refuses a dirty git tree unless --allow-dirty is given (tests).
"""
from __future__ import annotations

import argparse
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wrongdoor import __version__  # noqa: E402
from wrongdoor.verify import git_state  # noqa: E402

INCLUDE_DIRS = ("wrongdoor", "tests", "tools", "docs", "evidence", "heldout", "pages_src")
INCLUDE_FILES = ("README.md", "DESIGN.md", "LICENSE", "ruff.toml", "requirements-dev.txt")
EXCLUDE_DIR_NAMES = {"__pycache__", ".git", ".superpowers", "wrongdoor-data", "Wrong Door Plan", "dist", "_pages",
                     "scratch", "pyodide"}
EXCLUDE_SUFFIXES = (".pyc", ".pyo", ".db", ".db-wal", ".db-shm", "-wal", "-shm", ".log")

RUN_BAT = "@echo off\r\npython -m wrongdoor %*\r\n"
RUN_SH = "#!/usr/bin/env sh\nexec python3 -m wrongdoor \"$@\"\n"


def _should_skip(rel: Path) -> bool:
    if any(part in EXCLUDE_DIR_NAMES for part in rel.parts):
        return True
    if rel.parts[:2] == ("docs", "superpowers"):
        return True
    name = rel.name
    if any(name.endswith(suf) for suf in EXCLUDE_SUFFIXES):
        return True
    return False


def build_release(out_dir: Path | None = None, repo: Path | None = None, allow_dirty: bool = False,
                  *, final: bool = False) -> Path:
    root = repo or ROOT
    if final:
        ai = root / "docs" / "AI.md"
        if not ai.is_file() or re.search(r"\bpending\b", ai.read_text(encoding="utf-8"), re.I):
            raise SystemExit("Final release requires a completed AI-use record in docs/AI.md.")
    g = git_state(root)
    if not allow_dirty and (g.commit is None or g.dirty is not False):
        raise SystemExit("build_release needs a clean, committed git tree.")
    dest_dir = out_dir or (root / "dist")
    dest_dir.mkdir(parents=True, exist_ok=True)
    zip_path = dest_dir / f"wrong-door-{__version__}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname in INCLUDE_FILES:
            src = root / fname
            if src.is_file():
                zf.write(src, fname)
            else:
                print(f"warning: missing release file {fname}", file=sys.stderr)
        for dname in INCLUDE_DIRS:
            base = root / dname
            if not base.is_dir():
                continue
            for path in sorted(base.rglob("*")):
                if not path.is_file():
                    continue
                rel = path.relative_to(root)
                if _should_skip(rel):
                    continue
                zf.write(path, rel.as_posix())
        zf.writestr("VERSION", f"{__version__} {g.commit or 'unknown'}\n")
        zf.writestr("run.bat", RUN_BAT)
        info = zipfile.ZipInfo("run.sh")
        info.external_attr = 0o755 << 16
        zf.writestr(info, RUN_SH)
    return zip_path


def build_pyz(out_dir: Path | None = None, repo: Path | None = None) -> Path:
    """Bundle the runnable package and its licence into one file."""
    import shutil
    import tempfile
    import zipapp

    root = repo or ROOT
    dest_dir = out_dir or (root / "dist")
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / "wrongdoor.pyz"
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "app"
        shutil.copytree(root / "wrongdoor", stage / "wrongdoor",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))
        shutil.copyfile(root / "LICENSE", stage / "LICENSE")
        (stage / "__main__.py").write_text(
            "import runpy\nrunpy.run_module('wrongdoor', run_name='__main__', alter_sys=True)\n", encoding="utf-8")
        zipapp.create_archive(stage, target, interpreter="/usr/bin/env python3", compressed=True)
    return target


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=None)
    ap.add_argument("--allow-dirty", action="store_true")
    ap.add_argument("--final", action="store_true", help="Require the completed AI-use record.")
    args = ap.parse_args()
    out = Path(args.out) if args.out else None
    path = build_release(out_dir=out, allow_dirty=args.allow_dirty, final=args.final)
    print(f"wrote {path}")
    print(f"wrote {build_pyz(out_dir=out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
