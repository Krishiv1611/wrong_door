"""The static attendee website: plain HTML pages, no scripts, relative links only, that answer old tickets offline.

The desk's "Publish for your website" writes it; the GitHub Pages demo ships one. The export is staged into
``<out>.new``, every link is checked, and only then swapped in, so a failed export never loses the last good copy.
"""
from __future__ import annotations

import hashlib
import re
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, List, Optional, Sequence, Set, Tuple

from wrongdoor import templates
from wrongdoor.store import Revision
from wrongdoor.templates import esc
from wrongdoor.views import _hm, answer_text, attendee_lookup, card_lines, door_card, published_history


def _slug(value: str, taken: Optional[set] = None) -> str:
    """A file name for a room or talk ID: lower-case ASCII, with a short hash when needed to stay unique."""
    base = re.sub(r"[^A-Za-z0-9._-]", "_", value).lstrip(".").lower()
    digest = hashlib.sha1(value.encode("utf-8")).hexdigest()
    if not base:
        slug = f"_{digest[:6]}"
    elif any(ord(ch) > 127 for ch in value):
        slug = f"{base}-{digest[:6]}"
    else:
        slug = base
    if taken is not None:
        size = 6
        while slug in taken:  # case-insensitive file systems: "A B" and "A_B" must not share a file
            slug = f"{base or '_'}-{digest[:size]}"
            size += 2
        taken.add(slug)
    return slug


class _Site:
    """One export in progress: where pages go, what they say, and which files were written."""

    def __init__(self, revs: Sequence[Revision], baseline_rev: int, staging: Path, generated: Optional[datetime]):
        self.revs, self.baseline_rev, self.staging = revs, baseline_rev, staging
        self.head = revs[-1]
        self.stamp = (generated or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")
        self.hist = published_history(revs, baseline_rev)
        self.written: List[Path] = []
        self.room_ids = sorted(set(self.head.snapshot.rooms) | {p.room for ps in self.hist.values() for p in ps})
        self.talk_ids = sorted(set(self.hist) | set(self.head.snapshot.sessions))
        taken_rooms: Set[str] = set()
        taken_talks: Set[str] = set()
        self.room_slugs = {r: _slug(r, taken_rooms) for r in self.room_ids}
        self.talk_slugs = {g: _slug(g, taken_talks) for g in self.talk_ids}
        self.days: Set[date] = set()
        self.removed: List[Tuple[str, str]] = []

    def page(self, path: Path, title: str, body: str, home: str) -> None:
        path.write_text(templates.render("static_site/page.html", {
            "title": esc(title), "body": body, "update": esc(self.head.number), "generated": esc(self.stamp),
            "home": home}), encoding="utf-8")
        self.written.append(path)

    def room_pages(self) -> None:
        for room_id in self.room_ids:
            days = sorted({p.start.date() for ps in self.hist.values() for p in ps if p.room == room_id}
                          | {c.start.date() for c in self.head.closures if c.room == room_id})
            self.days.update(days)
            sections = []
            for day in days:
                card = door_card(self.revs, room_id, self.baseline_rev, day)
                lines = "".join(f'<p class="{esc(kind)}">{esc(text)}</p>' for kind, text in card_lines(card, day))
                sections.append(f"<h2>{esc(day.strftime('%A %d %B'))}</h2>{lines or '<p>No changes.</p>'}")
            room = self.head.snapshot.rooms.get(room_id)
            label = room_id if room is None or room.label == room_id else f"{room_id} ({room.label})"
            body = (f"<h1>{esc(label)}</h1><p>Were you told to come here? This is where each talk is now.</p>"
                    + "".join(sections))
            self.page(self.staging / "rooms" / f"{self.room_slugs[room_id]}.html", label, body, "../index.html")

    def talk_pages(self) -> None:
        current = self.head.snapshot.sessions
        for guid in self.talk_ids:
            # Answer as of before the talk starts: a static page cannot know the live time of day.
            when = min((p.start for p in self.hist.get(guid, [])), default=None) or current[guid].start
            found = [a for a in attendee_lookup(self.revs, guid, self.baseline_rev, when - timedelta(hours=1))
                     if a.guid == guid]
            if not found:
                continue
            a = found[0]
            body = f"<h1>{esc(a.title)}</h1><p class=\"redirect\">{esc(answer_text(a))}</p>"
            self.page(self.staging / "talks" / f"{self.talk_slugs[guid]}.html", a.title, body, "../index.html")
            if a.state == "not_listed":
                self.removed.append((guid, a.title))

    def index_page(self, base_url: Optional[str]) -> None:
        days = "".join(f"<li>{esc(d.strftime('%A %d %B'))}</li>" for d in sorted(self.days))
        rooms = "".join(f'<li><a href="rooms/{esc(self.room_slugs[r])}.html">{esc(r)}</a></li>' for r in self.room_ids)
        live = sorted((x for x in self.head.snapshot.sessions.values() if x.status != "removed"),
                      key=lambda x: (x.start, x.room))
        talks = "".join(f'<li><a href="talks/{esc(self.talk_slugs[x.guid])}.html">{esc(_hm(x.start))} '
                        f"{esc(x.title)}</a> · {esc(x.room)}</li>" for x in live)
        removed = "".join(f'<li><a href="talks/{esc(self.talk_slugs[g])}.html">{esc(t)}</a></li>'
                          for g, t in self.removed)
        body = ("<h1>Find your talk</h1>" + (f"<h2>Days</h2><ul>{days}</ul>" if days else "")
                + f"<h2>Rooms</h2><ul>{rooms}</ul><h2>Talks</h2><ul>{talks}</ul>"
                + (f"<h2>Removed talks</h2><ul>{removed}</ul>" if removed else "")
                + (f"<p>Online at {esc(base_url)}</p>" if base_url else ""))
        self.page(self.staging / "index.html", "Find your talk", body, "index.html")

    def check_links(self) -> None:
        for f in self.written:
            for link in re.findall(r'href="([^"]+)"', f.read_text(encoding="utf-8")):
                if not (f.parent / link.split("#")[0]).resolve().exists():
                    raise OSError(f"Broken link in {f.name}: {link}")


def _swap_in(staging: Path, out: Path, prev: Path) -> None:
    """Replace ``out`` with ``staging``, keeping the old copy in ``prev``; restore it if the swap fails."""
    if prev.exists():
        shutil.rmtree(prev)
    moved_old = False
    if out.exists():
        out.rename(prev)
        moved_old = True
    try:
        staging.rename(out)
    except BaseException:
        if moved_old and prev.exists() and not out.exists():
            prev.rename(out)
        raise


def render_static_site(revs: Sequence[Revision], baseline_rev: int, out_dir: Any, base_url: Optional[str],
                       generated: Optional[datetime] = None) -> List[Path]:
    """Write the site into ``out_dir`` (staged, link-checked, then swapped in). Returns the files written."""
    out = Path(out_dir)
    staging, prev = out.with_name(out.name + ".new"), out.with_name(out.name + ".prev")
    if staging.exists():
        shutil.rmtree(staging)
    (staging / "rooms").mkdir(parents=True)
    (staging / "talks").mkdir(parents=True)
    site = _Site(revs, baseline_rev, staging, generated)
    try:
        site.room_pages()
        site.talk_pages()
        site.index_page(base_url)
        site.check_links()
        _swap_in(staging, out, prev)
    except BaseException:
        if staging.exists():
            shutil.rmtree(staging)
        raise
    return [out / p.relative_to(staging) for p in site.written]

