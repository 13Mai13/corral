"""Bring closed Claude sessions back: the recently closed list, and the set that was
open in `cc` last time (so a reboot doesn't cost you your sessions).

Claude keeps every conversation in ~/.claude/projects/<dir>/<session-id>.jsonl, and
`claude --resume <id>`, run in the session's directory, continues it with the same id.
"""

import json
import os
from dataclasses import dataclass

from . import paths
from .sessions import _scan_tail

_HEAD = 64 * 1024


@dataclass
class Closed:
    session_id: str
    cwd: str
    title: str
    last_active: float  # seconds

    @property
    def label(self) -> str:
        return self.title or os.path.basename(self.cwd) or self.session_id[:8]


def read_head(path: str) -> tuple[str, str]:
    """(cwd, entrypoint) from the first message row of a transcript, or ("", "")."""
    try:
        with open(path, "rb") as f:
            head = f.read(_HEAD)
    except OSError:
        return "", ""
    for raw in head.split(b"\n"):
        if b'"cwd"' not in raw:
            continue
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("cwd"):
            return str(row["cwd"]), str(row.get("entrypoint") or "")
    return "", ""


def closed_sessions(live_ids: set[str], limit: int = 50) -> list[Closed]:
    """Recently used interactive sessions that aren't running, newest first.

    Skips `claude -p` runs, subagent transcripts and sessions whose directory is gone.
    """
    files = []
    for f in paths.PROJECTS_DIR.glob("*/*.jsonl"):  # subagents live one level deeper
        try:
            files.append((f.stat().st_mtime, f))
        except OSError:
            continue
    files.sort(reverse=True)
    out: list[Closed] = []
    for mtime, f in files:
        sid = f.stem
        if sid in live_ids:
            continue
        cwd, entry = read_head(str(f))
        if not cwd or entry.startswith("sdk") or not os.path.isdir(cwd):
            continue
        try:
            title, last = _scan_tail(str(f), f.stat().st_size)
        except OSError:
            continue
        out.append(Closed(sid, cwd, title, last or mtime))
        if len(out) >= limit:
            break
    return out


def open_entries(sessions) -> list[dict]:
    """What to remember about the sessions open in `cc` right now."""
    return [{"id": s.session_id, "cwd": s.cwd, "name": s.display_name}
            for s in sessions if s.session_id]


def next_open(prev: list, live: list[dict], gone_since: dict[str, float], now: float,
              grace: float = 5.0) -> list[dict]:
    """The open set to remember: everything live, plus sessions that vanished less than
    `grace` seconds ago. When tmux or the machine goes down, Claude can die a moment
    before the sidebar does; the grace keeps that last tick from forgetting them.
    `gone_since` is updated in place."""
    live_ids = {e["id"] for e in live}
    out = list(live)
    for e in prev or []:
        if not isinstance(e, dict) or not e.get("id"):
            continue
        sid = e["id"]
        if sid in live_ids:
            gone_since.pop(sid, None)
            continue
        since = gone_since.setdefault(sid, now)
        if now - since < grace:
            out.append(e)
        else:
            gone_since.pop(sid, None)
    return out


def restorable(last_open: list, live_ids: set[str]) -> list[dict]:
    """Entries from the last open set that aren't running and can still be resumed."""
    out, seen = [], set()
    for e in last_open or []:
        if not isinstance(e, dict):
            continue
        sid, cwd = e.get("id"), e.get("cwd")
        if not sid or sid in live_ids or sid in seen or not cwd or not os.path.isdir(cwd):
            continue
        seen.add(sid)
        out.append(e)
    return out
