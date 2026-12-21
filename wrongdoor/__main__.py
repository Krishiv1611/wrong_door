"""Command-line entry point: ``python -m wrongdoor``."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from wrongdoor import __version__, rules

MIN_PYTHON = (3, 10)


def check_python(version_info: tuple[int, int]) -> None:
    """Exit with code 2 and one line on stderr if Python is too old."""
    if tuple(version_info[:2]) < MIN_PYTHON:
        found = ".".join(str(part) for part in version_info[:2])
        print(
            f"Wrong Door needs Python 3.10 or newer; this is Python {found}.",
            file=sys.stderr,
        )
        raise SystemExit(2)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="wrongdoor", description="Wrong Door change desk")
    parser.add_argument("command", nargs="?",
                        choices=["serve", "verify", "drill", "heldout", "judge", "chaos", "restart"],
                        default="serve",
                        help="serve the desk (default), run the verify scorecard, run the E17 drill, "
                             "run the held-out cases, run the judge or chaos checks, or restart the local server")
    parser.add_argument("--version", action="version", version=f"wrongdoor {__version__}")
    parser.add_argument("--full", action="store_true", help="verify: also run the slow sections")
    parser.add_argument("--record", action="store_true", help="verify: write stamped evidence (clean tree only)")
    parser.add_argument("--quick", action="store_true", help="verify: a 5 s load check")
    parser.add_argument("--load-seconds", type=float, default=None, help="verify: load check duration")
    parser.add_argument("--sections", default=None, help="verify: comma-separated sections to run")
    parser.add_argument("--port", type=int, default=None,
                        help=f"port to serve on (default: the last one used, else {rules.DEFAULT_PORT})")
    parser.add_argument("--lan", action="store_true",
                        help="also serve door, volunteer and attendee pages on the local network")
    parser.add_argument("--base-path", default="",
                        help="serve under a path prefix, e.g. /wrong_door/live (default: the root)")
    parser.add_argument("--data-dir", default=None,
                        help="where the database lives (default: ./wrongdoor-data for serve, temp dir for drill)")
    parser.add_argument("--unsafe", default=None, metavar="BUG",
                        help="judge/chaos: plant one catalogued bug (tools/sabotage_catalogue.py list); expect a FAIL")
    parser.add_argument("--seed", type=int, default=7, help="chaos: seed for the kill schedule and actions")
    parser.add_argument("--duration", type=float, default=30.0, help="chaos: seconds of kills before settling")
    parser.add_argument("--runs", type=int, default=1, help="chaos: run consecutive seeds starting at --seed")
    parser.add_argument("--shrink", action="store_true", help="chaos: minimize the known old-sheet-current failure")
    parser.add_argument("--supervised", action="store_true",
                        help="run the server under a supervisor so the desk can restart it for real")
    parser.add_argument("--no-supervisor", action="store_true",
                        help="single process (the default; kept so older commands still work)")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    return parser


def _planted(unsafe: str, command: list[str]) -> int:
    """Rerun a command in a separate process with one catalogued bug planted (3 = caught, 1 = missed)."""
    import subprocess
    from pathlib import Path

    tool = Path(__file__).resolve().parent.parent / "tools" / "sabotage_catalogue.py"
    if not tool.is_file():
        print("--unsafe needs tools/sabotage_catalogue.py from a clone or the release ZIP.", file=sys.stderr)
        return 2
    rc = subprocess.call([sys.executable, str(tool), "serve", unsafe, *command])
    if rc == 2:
        return 2
    print("CAUGHT: the planted bug made at least one check fail." if rc == 1
          else "MISSED: every check passed with the bug planted.", flush=True)
    return 3 if rc == 1 else 1


def _missing_full_tools(command: str, need_tests: bool = False) -> bool:
    """Explain clearly when a single-file .pyz lacks tools/ or tests/ needed for full checks."""
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    missing = [rel for rel in (("tools/audit_db.py",) + (("tests/test_mutations.py",) if need_tests else ()))
               if not (root / rel).is_file()]
    if not missing:
        return False
    print(f"Full {command} needs {', '.join(missing)} from the release ZIP or a source checkout, "
          "not the single-file .pyz.\nWith wrongdoor.pyz, run: python wrongdoor.pyz drill  or  "
          "python wrongdoor.pyz verify --sections benchmark", file=sys.stderr)
    return True


def _chaos(seed: int, duration: float, unsafe: str | None, runs: int) -> int:
    if unsafe is not None:
        return _planted(unsafe, ["chaos", "--seed", str(seed), "--duration", str(duration), "--runs", str(runs)])
    if _missing_full_tools("chaos"):
        return 2
    from wrongdoor import chaos

    return chaos.run(seed, duration) if runs == 1 else chaos.run_many(seed, duration, runs)


def _judge(unsafe: str | None) -> int:
    """Run the judge checks; with --unsafe, in a separate process with one planted bug (3 = caught, 1 = missed)."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # talk titles are not all ASCII; Windows consoles default to cp1252
    if unsafe is None:
        if _missing_full_tools("judge", need_tests=True):
            return 2
        from wrongdoor import judge

        return judge.run(sys.stdout)
    return _planted(unsafe, ["judge"])


def main(argv: list[str] | None = None) -> int:
    check_python(sys.version_info[:2])
    args = build_parser().parse_args(argv)
    if args.command == "verify":
        from wrongdoor import verify

        sections = args.sections.split(",") if args.sections else None
        return verify.main(args.full, args.record, args.quick, args.load_seconds, sections)
    if args.command == "judge":
        return _judge(args.unsafe)
    if args.command == "chaos":
        if args.shrink:
            from wrongdoor.chaos_shrink import main as shrink_main

            return shrink_main(args.seed, args.unsafe)
        return _chaos(args.seed, args.duration, args.unsafe, args.runs)
    if args.command == "restart":
        from wrongdoor.restart import restart

        return restart(Path(args.data_dir or "wrongdoor-data"), args.port, args.base_path)
    if args.command == "heldout":
        from wrongdoor import heldout

        return heldout.main(args.data_dir)  # --data-dir names the held-out folder (default ./heldout)
    if args.command == "drill":
        import tempfile
        from wrongdoor import drillscript

        if args.data_dir is not None:
            return 0 if drillscript.run(Path(args.data_dir), sys.stdout) else 1
        with tempfile.TemporaryDirectory() as tmp:
            return 0 if drillscript.run(Path(tmp) / "data", sys.stdout) else 1
    if args.supervised and not args.child and not args.no_supervisor:
        from wrongdoor import supervisor

        child_argv: list[str] = []
        if args.data_dir is not None:
            child_argv += ["--data-dir", args.data_dir]
        if args.port is not None:
            child_argv += ["--port", str(args.port)]
        if args.lan:
            child_argv.append("--lan")
        if args.base_path:
            child_argv += ["--base-path", args.base_path]
        return supervisor.run(child_argv)
    from wrongdoor.web import serve

    serve(Path(args.data_dir or "wrongdoor-data"), args.port, args.lan, args.base_path, supervised=args.child)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
