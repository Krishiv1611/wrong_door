"""Server-rendered pages. Every value is escaped before it reaches a template."""
from __future__ import annotations

import html
from pathlib import Path
from string import Template
from typing import Mapping

DIR = Path(__file__).parent


def esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def render(name: str, values: Mapping[str, str]) -> str:
    """Fill ``$name`` placeholders. Callers pass already-escaped HTML fragments only."""
    return Template((DIR / name).read_text(encoding="utf-8")).substitute(values)
