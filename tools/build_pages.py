"""Build the static GitHub Pages snapshot in _pages/ using only Wrong Door's own code paths (E8)."""
from __future__ import annotations

import argparse
import hashlib
import html
import io
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from functools import lru_cache
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.fill_claims import MARK, lookup, shown  # noqa: E402
from tools.make_hero import render as render_hero  # noqa: E402
from wrongdoor import benchmark, drillscript, history, site, views  # noqa: E402
from wrongdoor.store import Store  # noqa: E402
from wrongdoor.verify import git_state  # noqa: E402


def _footer(commit: str, built_at: str) -> str:
    return (f"Commit {html.escape(commit)} · Built {html.escape(built_at)} · "
            "The app runs offline on your own laptop; this site is a static snapshot.")


def _history_html(footer: str) -> str:
    res = benchmark.run_benchmark()
    j, a = history.load_history()
    revs = [j, a]
    spec = json.loads((history.DATA / "expected_answers.json").read_text(encoding="utf-8"))
    rows_html: List[str] = []
    # Also note honest split of benchmark answers.
    wd = res.counts["wrong_door"]
    summary_line = (
        f"Across 64 changed FOSDEM tickets, {wd['individual_direct']} get individual directions, "
        f"{wd['grouped_direct']} share a track notice, and {wd['not_listed_direct']} report that the talk is "
        "no longer on the schedule."
    )
    for row, item in zip(res.rows, spec["rows"]):
        arrive = datetime.fromisoformat(item["arrive_at"])
        day = datetime.fromisoformat(item["old_start"]).date()
        card = views.door_card(revs, item["old_room"], 1, day, now=arrive)
        line = next((r for r in card.redirects if r.guid == row.guid), None)
        session_track = j.snapshot.sessions[row.guid].track if row.guid in j.snapshot.sessions else None
        group = next((g for g in card.grouped if g.track == session_track), None)
        if line is not None:
            vis = views.redirect_text(line, day)
            help_kind = "not listed notice" if item["expected"]["state"] == "not_listed" else "individual direction"
        elif group is not None and item["expected"]["state"] == "go_to":
            vis = f"The {group.track} devroom is now in {group.to_room}" + (" · same times" if group.same_times else "")
            help_kind = f"shared track notice ({group.track})"
        else:
            ans = [x for x in views.attendee_lookup(revs, row.guid, 1, arrive) if x.guid == row.guid]
            vis = views.answer_text(ans[0]) if ans else "—"
            help_kind = "attendee lookup" if ans else "missing"
        verdicts = " · ".join(f"{s}: {row.outcomes[s]}" for s in benchmark.SYSTEMS)
        row_id = f"t-{html.escape(row.guid)}"
        rows_html.append(
            f'<tr class="hist-row" id="{row_id}">'
            f'<td><a href="#{row_id}">{html.escape(row.title)}</a></td>'
            f"<td>{html.escape(item['old_room'])} · {html.escape(item['old_start'][:10])} "
            f"{html.escape(item['old_start'][11:16])}</td>"
            f"<td>{html.escape(help_kind)}</td>"
            f"<td>{html.escape(vis)}</td>"
            f"<td>{html.escape(verdicts)}</td>"
            "</tr>"
        )
    nav_script = (
        '<script>'
        'const b=document.getElementById("pick-next");'
        'if(b){b.onclick=()=>{const rows=[...document.querySelectorAll(".hist-row")];'
        'const i=rows.findIndex(r=>"#"+r.id===location.hash);'
        'const nxt=rows[(i+1)%rows.length];location.hash=nxt.id;nxt.scrollIntoView();};}'
        '</script>'
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>64-ticket real history · Wrong Door</title>'
        '<link rel="stylesheet" href="../pages.css"></head><body>'
        '<header><h1><span class="mark" aria-hidden="true">↱</span> 64-ticket real history</h1>'
        f'<p>{html.escape(history.HISTORY_SOURCE)}</p></header>'
        '<main><nav><a href="../index.html">Back to overview</a>'
        '<a href="../replay.html">Interactive replay</a>'
        '<a href="../evidence/benchmark.json">Benchmark evidence</a></nav>'
        f'<section class="card"><p>{html.escape(summary_line)}</p>'
        '<p class="controls"><button type="button" id="pick-next">Show next recorded change</button> '
        '<a class="btn" href="../replay.html">Go to the simulated incident</a></p>'
        '<div class="table-wrap"><table>'
        '<thead><tr><th>Talk</th><th>Old ticket (room · day · time)</th><th>Help kind</th>'
        '<th>Visible sign line</th><th>System verdicts</th></tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody></table></div></section></main>'
        f'<footer>{footer}</footer>{nav_script}</body></html>\n'
    )


def _evidence_index(ev_dir: Path, footer: str) -> str:
    rows = []
    for path in sorted(ev_dir.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        counts = data.get("counts", {})
        summary = f"{counts.get('passed', 0)}/{counts.get('automated', 0)} passed"
        sim = "yes" if data.get("simulated") else "no"
        rows.append(
            "<tr>"
            f'<td><a href="{html.escape(path.name)}">{html.escape(data.get("section", path.stem))}</a></td>'
            f"<td>{html.escape(str(data.get('commit', 'unknown'))[:10])}</td>"
            f"<td>{html.escape(str(data.get('date_utc', '')))}</td>"
            f"<td>{html.escape(summary)}</td>"
            f"<td>{sim}</td>"
            "</tr>"
        )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Evidence files · Wrong Door</title>'
        '<link rel="stylesheet" href="../pages.css"></head><body>'
        '<header><h1><span class="mark" aria-hidden="true">↱</span> Evidence files</h1>'
        '<p>Stamped JSON outputs recorded by verify --full --record</p></header>'
        '<main><nav><a href="../index.html">Back to overview</a></nav>'
        '<section class="card"><div class="table-wrap"><table>'
        '<thead><tr><th>Section</th><th>Commit</th><th>Date (UTC)</th><th>Counts</th><th>Simulated</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div></section></main>'
        f'<footer>{footer}</footer></body></html>\n'
    )


def _fill_claim_markers(text: str) -> str:
    return MARK.sub(lambda m: m.group(1) + shown(lookup(m.group(2), m.group(3))) + m.group(5), text)


def _rewrite_report(raw: str, footer: str) -> str:
    # Make stylesheet relative and append footer without loopback URLs.
    raw = raw.replace('href="/static/styles.css"', 'href="../static/styles.css"')
    note = f'<footer><p>{footer}</p></footer></body>'
    return raw.replace("</body>", note, 1) if "</body>" in raw else raw + note


# The real FOSDEM 2025 Swift time swap, prefilled in the archive lookup.
TICKET_LINK = ("live/?go=history/ticket%3Froom%3DK.4.401%26day%3D2025-02-01"
               "%26time%3D15%3A10%26title%3DSwift")
LIVE_MORE = ('<a class="btn" href="live/?moment=old-sheet-up">Take the old sheet down</a> '
             '<a class="btn" href="live/#rule-demo">Break a rule</a>')
LIVE_LINK = ('<p class="live-cta"><a class="live-cta-button" href="' + TICKET_LINK + '">Check your ticket</a> '
             '<a class="live-cta-link" href="replay.html">See the incident in 60 seconds</a> · '
             '<a class="live-cta-link" href="live/">Open the full live desk</a></p>'
             '<p class="live-note">The real Wrong Door runs in your browser tab (Try it in your browser): desk, door '
             "wall, signs and volunteer view. Nothing is sent to a server. First visit downloads about 7 MB "
             "(plus ~5 MB of moment snapshots).</p>")
NO_LIVE = ('<p class="live-cta">The live demo is not in this build. '
           "Run it locally: <code>python -m wrongdoor</code></p>")
NOT_FOUND_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Not found · Wrong Door</title></head>
<body><p id="msg">This page does not exist.</p>
<script>
// A path inside the live demo is not a missing page: the demo is not installed in this browser yet.
const m = location.pathname.match(/^(.*\\/live\\/)(.+)$/);
if (m) {
  document.getElementById("msg").textContent = "Opening the live demo first…";
  location.replace(m[1] + "?go=" + encodeURIComponent(m[2] + location.search));
}
</script></body></html>
"""
LIVE_FILES = ("index.html", "sw.js", "boot.js", "live.css", "server.py")
LIVE_TOOLS = ("audit_db.py", "check_plan.py", "check_trace.py", "demo_rules.py", "sabotage_catalogue.py")
MOMENTS = ("start", "after-publish", "old-sheet-up", "closed")


def _snapshot_db(db_path: Path, out_path: Path) -> None:
    """Copy a live WAL SQLite database into a standalone single-file database."""
    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(out_path))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def build_moments(out_dir: Path) -> None:
    """Prebuild sandbox databases at the four named drill moments using drillscript step methods."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        data_dir = Path(tmp) / "data"
        db = data_dir / "wrongdoor.db"
        srv = drillscript._Server(data_dir, port=0)
        try:
            drill = drillscript._Drill(srv, io.StringIO())
            _snapshot_db(db, out_dir / "start.db")
            drill.steps_1_to_4()
            _snapshot_db(db, out_dir / "after-publish.db")
            drill.steps_5_and_6()
            _snapshot_db(db, out_dir / "old-sheet-up.db")
            drill.steps_7_and_8()
            _snapshot_db(db, out_dir / "closed.db")
        finally:
            srv.stop()


def provenance_hashes(root: Path) -> Dict[str, str]:
    """The Pyodide files and SHA-256s recorded in pages_src/live/PROVENANCE.md."""
    text = (root / "pages_src" / "live" / "PROVENANCE.md").read_text(encoding="utf-8")
    return dict(re.findall(r"^\| ([\w.-]+) \| `([0-9a-f]{64})` \|$", text, re.M))


def live_zip_members(root: Path) -> Dict[str, Path]:
    """Archive name -> file: the wrongdoor package (no caches) plus LIVE_TOOLS."""
    members = {p.relative_to(root).as_posix(): p for p in sorted((root / "wrongdoor").rglob("*"))
               if p.is_file() and "__pycache__" not in p.parts}
    for name in LIVE_TOOLS:
        members[f"tools/{name}"] = root / "tools" / name
    return members


@lru_cache(maxsize=1)
def instant_ticket_json() -> str:
    """Generate the old-ticket preview with the same archive resolver as the live app."""
    from dataclasses import asdict
    from datetime import date
    from wrongdoor import history

    revisions = history.load_history()
    tickets = {(s.room, s.start.date(), s.start.strftime("%H:%M"), s.title, None)
               for s in revisions[0].snapshot.sessions.values() if s.status != "removed"}
    swift = ("K.4.401", date(2025, 2, 1), "15:10", "Swift")
    tickets.add((*swift, None))
    tickets.update((*swift, s.guid) for s in history.ticket_candidates(revisions, *swift))
    answers = {}
    for room, day, clock, title, guid in sorted(tickets, key=lambda ticket: (*ticket[:4], ticket[4] or "")):
        answer, choices = history.resolve_ticket(revisions, room, day, clock, title, guid)
        key = json.dumps((room, day.isoformat(), clock, title, guid), ensure_ascii=False, separators=(",", ":"))
        answers[key] = asdict(answer) if answer else {
            "choices": [{"guid": session.guid, "title": session.title} for session in choices],
        }
    return json.dumps(answers, ensure_ascii=False, separators=(",", ":")) + "\n"


def build_live(out: Path, root: Path, pyodide_cache: Optional[Path]) -> bool:
    """Pack the live demo into out/live/, or say on the landing page that this build has none."""
    if pyodide_cache is None:
        return False
    live = out / "live"
    (live / "pyodide").mkdir(parents=True, exist_ok=True)
    hashes = provenance_hashes(root)
    for name, want in hashes.items():
        data = (Path(pyodide_cache) / name).read_bytes()
        got = hashlib.sha256(data).hexdigest()
        if got != want:
            raise SystemExit(f"Pyodide file {name} does not match PROVENANCE.md ({got} != {want}).")
        (live / "pyodide" / name).write_bytes(data)
    with zipfile.ZipFile(live / "wrongdoor.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for arc, path in live_zip_members(root).items():
            z.write(path, arc)
    build_moments(live / "moments")
    build = hashlib.sha256()
    for name, digest in sorted(hashes.items()):
        build.update(f"{name}:{digest}\n".encode("utf-8"))
    for name in LIVE_FILES:
        shutil.copy2(root / "pages_src" / "live" / name, live / name)
        build.update((live / name).read_bytes())
    build.update((live / "wrongdoor.zip").read_bytes())
    instant = instant_ticket_json()
    (live / "instant.json").write_text(instant, encoding="utf-8", newline="\n")
    build.update(instant.encode("utf-8"))
    for name in MOMENTS:
        build.update((live / "moments" / f"{name}.db").read_bytes())
    sw = live / "sw.js"  # a new cache name whenever any packed file changes, so a deploy is never stale
    sw.write_text(sw.read_text(encoding="utf-8").replace("$build", build.hexdigest()[:16]), encoding="utf-8")
    return True


def build_pages(out_dir: Optional[Path] = None, repo: Optional[Path] = None,
                allow_dirty: bool = False, allow_missing_evidence: bool = False,
                pyodide_cache: Optional[Path] = None) -> Dict[str, Any]:
    root = repo or ROOT
    g = git_state(root)
    if not allow_dirty and (g.commit is None or g.dirty is not False):
        raise SystemExit("build_pages needs a clean, committed git tree.")
    ev_src = root / "evidence"
    if not allow_missing_evidence and not (ev_src / "benchmark.json").is_file():
        raise SystemExit("build_pages needs recorded evidence/*.json.")
    out = out_dir or (root / "_pages")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    built_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    commit_label = (g.commit or "unknown")[:10]
    footer = _footer(commit_label, built_at)

    # 1. Run both recovery orders from fresh temp stores to capture truthful, sanitized traces + static site.
    frames: List[Dict[str, Any]] = []
    drill_secrets: List[str] = []
    trace = drillscript.run_trace_pair(io.StringIO(), commit=commit_label)
    with tempfile.TemporaryDirectory() as tmp:
        data_dir = Path(tmp) / "data"
        buf = io.StringIO()
        ok = drillscript.run(data_dir, buf, frames=frames)
        if not ok:
            raise RuntimeError("drillscript.run failed while building Pages")
        store = Store.open(data_dir / "wrongdoor.db")
        ev = next(e["id"] for e in store.list_events() if e["kind"] == "simulated-incident")
        revs = store.revisions(ev)
        site.render_static_site(revs, 1, out / "demo" / "site", None)
        # Wrap static site label note.
        site_index = out / "demo" / "site" / "index.html"
        if site_index.is_file():
            s_txt = site_index.read_text(encoding="utf-8")
            note = ('<p><strong>Snapshot of a simulated incident on the real FOSDEM 2025 schedule.</strong></p>'
                    f'<footer><p>{footer}</p></footer></body>')
            site_index.write_text(s_txt.replace("</body>", note, 1), encoding="utf-8")
        raw_report = (data_dir / "report.html").read_text(encoding="utf-8")
        (out / "demo" / "report.html").write_text(_rewrite_report(raw_report, footer), encoding="utf-8")
        op_key = store.get_setting("operator_key")
        if op_key:
            drill_secrets.append(op_key)
        with store.read() as conn:
            for r in conn.execute("SELECT check_code FROM sheets").fetchall():
                drill_secrets.append(r["check_code"])

    # Enrich each preview frame with published vs last counted reported revision from the real HTTP trace.
    rc_steps = {s["step"]: s for s in trace["branches"]["reconnect_first"]["steps"]}
    for f in frames:
        snap = rc_steps.get(f["step"])
        if snap:
            f["published_rev"] = snap["published_rev"]
            ds = snap["doors"].get(f["door"], {})
            f["reported_rev"] = ds.get("reported_rev")
            f["screen_kind"] = ds.get("screen_kind")

    # 2. Replay frames, full dual-branch trace & static assets (pure sign-render.js only; no polling).
    (out / "replay").mkdir(parents=True, exist_ok=True)
    replay_json = json.dumps(frames, ensure_ascii=False)
    trace_json = json.dumps(trace, ensure_ascii=False)
    (out / "replay" / "e17.json").write_text(replay_json, encoding="utf-8")
    (out / "replay" / "trace.json").write_text(trace_json, encoding="utf-8")
    (out / "static").mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / "wrongdoor" / "static" / "sign-render.js", out / "static" / "sign-render.js")
    shutil.copy2(root / "wrongdoor" / "static" / "sign.js", out / "static" / "sign.js")
    shutil.copy2(root / "wrongdoor" / "static" / "base.js", out / "static" / "base.js")
    shutil.copy2(root / "wrongdoor" / "static" / "styles.css", out / "static" / "styles.css")
    shutil.copy2(root / "pages_src" / "pages.css", out / "pages.css")

    # 3. Copy desk screenshots.
    (out / "img").mkdir(parents=True, exist_ok=True)
    for name in ("desk-1366.png", "desk-390.png"):
        src = root / "docs" / "img" / name
        if src.is_file():
            shutil.copy2(src, out / "img" / name)
    # The ten-second moment, drawn from this build's own replay trace.
    (out / "img" / "hero.svg").write_text(render_hero(trace), encoding="utf-8", newline="\n")
    (out / "img" / "hero-dark.svg").write_text(render_hero(trace, dark=True), encoding="utf-8", newline="\n")

    # 4. Evidence copy + index.
    (out / "evidence").mkdir(parents=True, exist_ok=True)
    for path in sorted(ev_src.glob("*.json")):
        shutil.copy2(path, out / "evidence" / path.name)
    (out / "evidence" / "index.html").write_text(_evidence_index(out / "evidence", footer), encoding="utf-8")

    # 5. History page (64 rows).
    (out / "history").mkdir(parents=True, exist_ok=True)
    (out / "history" / "index.html").write_text(_history_html(footer), encoding="utf-8")

    # 6. Landing page & replay page.
    idx_tpl = (root / "pages_src" / "index.html").read_text(encoding="utf-8")
    # The live demo (real wrongdoor package on Pyodide), when a verified Pyodide cache is given.
    has_live = build_live(out, root, pyodide_cache)
    idx_html = _fill_claim_markers(idx_tpl).replace("$footer", footer)
    idx_html = idx_html.replace("$live_more", LIVE_MORE if has_live else "")
    idx_html = idx_html.replace("$live", LIVE_LINK if has_live else NO_LIVE)
    (out / "index.html").write_text(idx_html, encoding="utf-8")

    rep_tpl = (root / "pages_src" / "replay.html").read_text(encoding="utf-8")
    safe_trace_json = trace_json.replace("</", "<\\/")
    (out / "replay.html").write_text(
        rep_tpl.replace("$footer", footer).replace("$trace_json", safe_trace_json),
        encoding="utf-8",
    )

    # GitHub Pages answers any unknown path with this page. A link into the live demo (a scanned QR code, a
    # shared talk page) arrives before the demo is installed in that browser, so send it through live/?go=.
    if has_live:
        (out / "404.html").write_text(NOT_FOUND_HTML, encoding="utf-8")

    # 7. Jekyll bypass marker.
    (out / ".nojekyll").write_text("", encoding="utf-8")
    manifest = {"commit": g.commit, "dirty": g.dirty is not False or git_state(root) != g,
                "live": has_live, "built_at": built_at}
    (out / "build.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"out": out, "secrets": drill_secrets, "frames": len(frames), "live": has_live}


def publish_pages(out_dir: Path, repo: Path = ROOT) -> None:
    """Push _pages/ contents to gh-pages using a temporary git worktree (owner-authorized only)."""
    g = git_state(repo)
    if g.commit is None or g.dirty is not False:
        raise SystemExit("Refusing to publish Pages from a dirty git tree.")
    if not (repo / "evidence" / "benchmark.json").is_file():
        raise SystemExit("Refusing to publish Pages without recorded evidence.")
    with tempfile.TemporaryDirectory() as tmp:
        wt = Path(tmp) / "gh-pages"
        exists = subprocess.run(["git", "-C", str(repo), "show-ref", "--verify", "--quiet", "refs/heads/gh-pages"])
        if exists.returncode == 0:
            subprocess.run(["git", "-C", str(repo), "worktree", "add", str(wt), "gh-pages"], check=True)
        else:
            subprocess.run(["git", "-C", str(repo), "worktree", "add", "--orphan", "-b", "gh-pages", str(wt)],
                           check=True)
        try:
            for item in wt.iterdir():
                if item.name == ".git":
                    continue
                if item.is_dir():
                    shutil.rmtree(item)
                else:
                    item.unlink()
            shutil.copytree(out_dir, wt, dirs_exist_ok=True)
            subprocess.run(["git", "-C", str(wt), "add", "-A"], check=True)
            diff = subprocess.run(["git", "-C", str(wt), "diff", "--cached", "--quiet"])
            if diff.returncode != 0:
                subprocess.run(["git", "-C", str(wt), "commit", "-m", f"pages: snapshot at {g.commit[:7]}"], check=True)
                subprocess.run(["git", "-C", str(wt), "push", "origin", "gh-pages"], check=True)
        finally:
            subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(wt)], check=False)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="_pages")
    ap.add_argument("--allow-dirty", action="store_true")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--pyodide-cache", default=None,
                    help="folder with Pyodide 314.0.8 core files (see pages_src/live/PROVENANCE.md)")
    args = ap.parse_args()
    out = Path(args.out)
    res = build_pages(out_dir=out, allow_dirty=args.allow_dirty,
                      pyodide_cache=Path(args.pyodide_cache) if args.pyodide_cache else None)
    print(f"wrote {res['out']} ({res['frames']} replay frames; live demo {'included' if res['live'] else 'not built'})")
    if args.publish:
        publish_pages(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
