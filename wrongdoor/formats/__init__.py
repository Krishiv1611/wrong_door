"""Schedule formats: pretalx/frab ``schedule.xml`` and the documented CSV template.

Parsers return a ParseResult that accounts for every row read; they never write to the store and
never decide validity beyond what a single file can show (schedule.validate decides the rest).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

from wrongdoor.model import Schedule

MAX_SESSIONS = 5000
MAX_ROOMS = 200
MAX_TITLE = 300


@dataclass(frozen=True)
class ParseError:
    where: str
    message: str


@dataclass(frozen=True)
class ImportSummary:
    rows_read: int
    imported: int
    rejected: int
    blank: int
    ignored_columns: Tuple[str, ...]
    unknown_seat_rooms: Tuple[str, ...]
    derived_ids: int
    needs_review: Tuple[str, ...] = ()


@dataclass(frozen=True)
class ParseResult:
    schedule: Optional[Schedule]
    errors: Tuple[ParseError, ...]
    summary: ImportSummary


def empty_summary(rows_read: int = 0) -> ImportSummary:
    return ImportSummary(rows_read, 0, rows_read, 0, (), (), 0)


def fatal(where: str, message: str, rows_read: int = 0) -> ParseResult:
    return ParseResult(None, (ParseError(where, message),), empty_summary(rows_read))


from wrongdoor.formats.csvtemplate import parse_csv  # noqa: E402
from wrongdoor.formats.frab import export_frab, parse_frab  # noqa: E402

__all__ = ["ParseError", "ImportSummary", "ParseResult", "parse_csv", "parse_frab", "export_frab"]
