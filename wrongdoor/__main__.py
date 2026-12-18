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
    parser.add_argument("--version", action="version", version=f"wrongdoor {__version__}")
    parser.add_argument("--port", type=int, default=None,
                        help=f"port to serve on (default: the last one used, else {rules.DEFAULT_PORT})")
    parser.add_argument("--lan", action="store_true",
                        help="also serve door, volunteer and attendee pages on the local network")
    parser.add_argument("--data-dir", default="wrongdoor-data",
                        help="where the database lives (default: ./wrongdoor-data)")
    return parser


def main(argv: list[str] | None = None) -> int:
    check_python(sys.version_info[:2])
    args = build_parser().parse_args(argv)
    from wrongdoor.web import serve

    serve(Path(args.data_dir), args.port, args.lan)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
