"""Find live Claude Code sessions, match them to tmux panes and work out their state."""

import contextlib
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field

from . import debug, paths
from .tmux import Pane

WORKING, PERMISSION, WAITING, IDLE = "working", "permission", "waiting", "idle"
SHELLS = {"zsh", "bash", "sh", "fish", "-zsh", "-bash"}


@dataclass
class Session:
    pid: int
    session_id: str
    cwd: str
    name: str
    name_source: str
    status: str
    started_at: float  # seconds
    status_updated_at: float  # seconds
    pane: Pane | None = None
    state: str = IDLE
    pending_name: str | None = None
    title: str = ""  # Claude's ai-title from the transcript
    last_active: float = 0.0  # seconds; latest of the session file and the transcript
    state_since: float = 0.0  # seconds; when the session entered its current state
    doing: str | None = None  # the tool step it's running, e.g. "Bash pytest -x"
    reporting: bool = False  # its hooks have sent at least one event
    stuck: bool = False  # working, but nothing has moved for a while (see may_be_stuck)
    shared: bool = False  # another session works in the same checkout (see layout.shared_checkouts)
    asking: str = ""
    asked_at: float = 0.0  # when that permission prompt came (its hook event's time)  # what a permission prompt asks, from the hook's message
    pinned: bool = False  # pinned to the top (s)
    note: str = ""  # a one-line note (t); #words are tags
    git: object = None  # gitstate.GitState of its folder (looked up by the sidebar, not by commands)
    cost_today: float = 0.0
    extra: dict = field(default_factory=dict)

    @property
    def display_name(self) -> str:
        """A name you gave (or Claude picked) beats the transcript's title, which beats
        the dir-derived fallback like `jane-doe-c2`."""
        if self.pending_name:
            return self.pending_name
        if self.name and self.name_source != "derived":
            return self.name
        return self.title or self.name or os.path.basename(self.cwd) or "claude"

    @property
    def shell_running(self) -> bool:
        return self.status == "shell"

    @property
    def pane_id(self) -> str:
        return self.pane.id if self.pane else ""

    @property
    def needs_you(self) -> bool:
        return self.state in (PERMISSION, WAITING)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


REUSE_SLACK = 10  # seconds: a process may start a little before its session file says


def parse_etime(text: str) -> int | None:
    """Seconds from ps's elapsed time: `mm:ss`, `hh:mm:ss` or `d-hh:mm:ss`."""
    days, _, rest = text.strip().rpartition("-")
    try:
        parts = [int(x) for x in rest.split(":")]
        d = int(days) if days else 0
    except ValueError:
        return None
    if not 2 <= len(parts) <= 3:
        return None
    h, m, sec = ([0] + parts)[-3:]
    return d * 86400 + h * 3600 + m * 60 + sec


def process_starts() -> dict[int, float]:
    """pid → when the process started (seconds), for every process."""
    res = subprocess.run(["ps", "-eo", "pid=,etime="], capture_output=True, text=True)
    now, out = time.time(), {}
    for line in res.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit() and (age := parse_etime(parts[1])) is not None:
            out[int(parts[0])] = now - age
    return out


def read_claude_sessions() -> list[Session]:
    """Live sessions from Claude's session files. A file whose pid is gone, or now belongs to
    a newer process (the pid was reused), is skipped."""
    out = []
    starts = None
    for f in paths.SESSIONS_DIR.glob("*.json"):
        try:
            d = json.loads(f.read_text())
        except (OSError, ValueError) as e:
            debug.log("skip", file_name=f.name, why=f"unreadable: {e}")
            continue
        pid = d.get("pid")
        if not isinstance(pid, int) or d.get("kind", "interactive") != "interactive":
            continue  # not an interactive session (or not a session file at all)
        if not _alive(pid):
            debug.log("skip", pid=pid, why="process gone")
            continue
        started_at = (d.get("startedAt") or 0) / 1000
        if started_at:
            starts = process_starts() if starts is None else starts  # one ps call, only if needed
            if starts.get(pid, 0) > started_at + REUSE_SLACK:
                debug.log("skip", pid=pid, why="pid reused")
                continue  # that pid is someone else's now
        out.append(
            Session(
                pid=pid,
                session_id=d.get("sessionId", ""),
                cwd=d.get("cwd", ""),
                name=d.get("name") or "",
                name_source=d.get("nameSource") or "",
                status=d.get("status", "idle"),
                started_at=started_at,
                status_updated_at=(d.get("statusUpdatedAt") or d.get("updatedAt") or 0) / 1000,
            )
        )
    return out


def pid_ttys() -> dict[int, str]:
    res = subprocess.run(["ps", "-eo", "pid=,tty="], capture_output=True, text=True)
    out = {}
    for line in res.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] not in ("??", "-"):
            out[int(parts[0])] = "/dev/" + parts[1]
    return out


def attach_panes(sessions: list[Session], panes: list[Pane]) -> None:
    ttys = pid_ttys()
    by_tty = {p.tty: p for p in panes}
    for s in sessions:
        s.pane = by_tty.get(ttys.get(s.pid, ""))


def read_event(session_id: str) -> dict | None:
    """The session's latest hook event. A plugin installed before the rename to corral
    still writes to the old state folder, so that is read too (newest wins)."""
    best = None
    for d in (paths.EVENTS_DIR, paths.LEGACY_EVENTS_DIR):
        try:
            ev = json.loads((d / f"{session_id}.json").read_text())
        except (OSError, ValueError):
            continue
        if isinstance(ev, dict) and (best is None or (ev.get("ts") or 0) > (best.get("ts") or 0)):
            best = ev
    return best


def derive_state(status: str, status_updated_at: float, event: dict | None, seen_at: float | None) -> str:
    """Pure: the sidebar state of one session.

    - permission: the last hook event is a permission/elicitation prompt
    - working: Claude says it is busy
    - waiting: idle and finished after you last looked at it
    - idle: idle and you have seen it since it finished
    """
    ev_name = (event or {}).get("event")
    ev_ts = float((event or {}).get("ts") or 0)
    # A denied prompt ends without a later hook; trust the session file if it moved on.
    moved_on = status in ("idle", "shell") and status_updated_at > ev_ts + 2
    if ev_name == "Notification" and _is_permission(event) and not moved_on:
        return PERMISSION
    if status not in ("idle", "shell"):  # "shell": idle, a background shell still runs
        return WORKING
    finished_at = max(status_updated_at, ev_ts if ev_name == "Stop" else 0)
    if seen_at is None or seen_at < finished_at:
        return WAITING
    return IDLE


def _is_permission(event: dict | None) -> bool:
    if not event:
        return False
    ntype = event.get("type") or ""
    if ntype in ("permission_prompt", "elicitation_dialog"):
        return True
    return not ntype and "permission" in (event.get("message") or "").lower()


_ANSI = re.compile(r"\x1b\[[0-9;:?]*[A-Za-z]")


def input_is_empty(captured: str) -> bool:
    """True when the Claude Code prompt box in a captured pane holds no typed text.

    The box is a `❯` line right under a `─` border. A dim/grey run right after the
    marker is the placeholder hint, not typed text.
    """
    lines = captured.splitlines()
    for i in range(len(lines) - 1, 0, -1):
        plain = _ANSI.sub("", lines[i])
        if not plain.lstrip().startswith("❯"):
            continue
        if not _ANSI.sub("", lines[i - 1]).strip().startswith("─"):
            continue
        rest = plain.lstrip()[1:].strip()
        if not rest:
            return True
        raw_after = lines[i].split("❯", 1)[1]
        m = re.match(r"\s*((?:\x1b\[[0-9;:]*m)+)", raw_after)
        codes = m.group(1) if m else ""
        return bool(re.search(r"\x1b\[(?:[0-9;]*;)?(?:2|90|38;5;(?:24[0-9]|8))m", codes))
    return False


# ---- transcript titles ------------------------------------------------------------

_TITLE_CACHE: dict[str, tuple[float, str, str, float]] = {}  # sid -> (mtime, path, title, last ts)
_TAIL = 512 * 1024


def _transcript_path(session_id: str) -> str | None:
    hit = _TITLE_CACHE.get(session_id)
    if hit and os.path.exists(hit[1]):
        return hit[1]
    for f in paths.PROJECTS_DIR.glob(f"*/{session_id}.jsonl"):
        return str(f)
    return None


def _scan_tail(path: str, size: int) -> tuple[str, float]:
    """(newest ai-title, newest message timestamp). Both repeat often, so the tail of
    the file usually has them; the whole file is read only when it does not."""
    from datetime import datetime

    title, last = "", 0.0
    with open(path, "rb") as f:
        for start in [max(size - _TAIL, 0), 0] if size > _TAIL else [0]:
            f.seek(start)
            for raw in reversed(f.read().split(b"\n")):
                is_title = b'"ai-title"' in raw or b'"custom-title"' in raw
                if not (is_title and not title) and not (b'"timestamp"' in raw and not last):
                    continue
                try:
                    row = json.loads(raw)
                except ValueError:
                    continue
                if is_title and not title:
                    t = row.get("aiTitle") or row.get("customTitle")
                    title = " ".join(str(t).split()) if t else ""
                ts = row.get("timestamp")
                if not last and isinstance(ts, str) and row.get("type") in ("user", "assistant", "system"):
                    with contextlib.suppress(ValueError):
                        last = datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
                if title and last:
                    return title, last
    return title, last


def attach_transcripts(sessions: list[Session]) -> None:
    for s in sessions:
        s.last_active = s.status_updated_at
        path = _transcript_path(s.session_id)
        if not path:
            continue
        try:
            st = os.stat(path)
        except OSError:
            continue
        hit = _TITLE_CACHE.get(s.session_id)
        if hit and hit[0] == st.st_mtime:
            _, _, title, last = hit
        else:
            title, last = _scan_tail(path, st.st_size)
            _TITLE_CACHE[s.session_id] = (st.st_mtime, path, title, last)
        s.title = title
        # The file's mtime moves on resizes and mode changes; message timestamps don't.
        s.last_active = max(s.last_active, last)


def ordered(sessions: list[Session], order: list[str], pins: list[str] | None = None) -> list[Session]:
    """Pinned sessions first (in the order they were pinned), then the order you arranged;
    ones you never moved follow, oldest first."""
    pinned = {sid: i for i, sid in enumerate(pins or [])}
    rank = {sid: i for i, sid in enumerate(order or [])}
    return sorted(
        sessions,
        key=lambda s: (
            pinned.get(s.session_id, len(pinned)),
            rank.get(s.session_id, len(rank)),
            s.started_at,
            s.pid,
        ),
    )


def moved(ids: list[str], sid: str, step: int) -> list[str]:
    """`ids` with `sid` moved `step` places (clamped at the ends)."""
    if sid not in ids:
        return list(ids)
    out = [i for i in ids if i != sid]
    pos = max(0, min(ids.index(sid) + step, len(out)))
    out.insert(pos, sid)
    return out


def activity(event: dict | None) -> str | None:
    """What a session is doing right now, from its latest hook event: "Bash pytest -x",
    "Edit app.py". None unless a tool is running."""
    if not event or event.get("event") != "PreToolUse" or not event.get("tool"):
        return None
    detail = " ".join(str(event.get("detail") or "").split())
    if detail.startswith(("/", "~")):
        detail = os.path.basename(detail.rstrip("/"))
    return f"{event['tool']} {detail}".strip()


def may_be_stuck(state: str, last_active: float, now: float, after: float) -> bool:
    """Working, yet nothing in its transcript for `after` seconds (0: never say so). A long
    test run looks the same, hence "may be"."""
    return state == WORKING and after > 0 and now - last_active >= after


def how_long(seconds: float) -> str:
    """A duration the way you'd say it: 12s, 3m, 2h, 1d (rounded down, never negative)."""
    s = int(max(seconds, 0))
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if s >= size:
            return f"{s // size}{unit}"
    return f"{s}s"


def ago(ts: float, now: float) -> str:
    d = max(now - ts, 0)
    if d < 60:
        return "now"
    if d < 3600:
        return f"{int(d // 60)}m ago"
    if d < 86400:
        return f"{int(d // 3600)}h ago"
    return f"{int(d // 86400)}d ago"
