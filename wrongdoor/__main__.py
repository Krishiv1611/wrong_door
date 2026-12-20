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
    parser.add_argument("command", nargs="?", choices=["serve", "verify", "drill", "heldout"], default="serve",
                        help="serve the desk (default), run the verify scorecard, run the E17 drill, "
                             "or run the sealed held-out cases in ./heldout")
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
    parser.add_argument("--supervised", action="store_true",
                        help="run the server under a supervisor so the desk can restart it for real")
    parser.add_argument("--no-supervisor", action="store_true",
                        help="single process (the default; kept so older commands still work)")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    check_python(sys.version_info[:2])
    args = build_parser().parse_args(argv)
    if args.command == "verify":
        from wrongdoor import verify

        sections = args.sections.split(",") if args.sections else None
        return verify.main(args.full, args.record, args.quick, args.load_seconds, sections)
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
