"""Command-line entry point: ``python -m wrongdoor``."""
from __future__ import annotations

import argparse
import sys

from wrongdoor import __version__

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
    return parser


def main(argv: list[str] | None = None) -> int:
    check_python(sys.version_info[:2])
    build_parser().parse_args(argv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
