"""Find live Claude Code sessions, match them to tmux panes and work out their state."""

import json
import os
import re
import subprocess
from dataclasses import dataclass, field

from . import paths
from .tmux import Pane

WORKING, PERMISSION, WAITING, IDLE = "working", "permission", "waiting", "idle"
SHELLS = {"zsh", "bash", "sh", "fish", "-zsh", "-bash"}


@dataclass
class Session:
    pid: int
    session_id: str
    cwd: str
    name: str
    status: str
    started_at: float          # seconds
    status_updated_at: float   # seconds
    pane: Pane | None = None
    state: str = IDLE
    pending_name: str | None = None
    cost_today: float = 0.0
    extra: dict = field(default_factory=dict)

    @property
    def display_name(self) -> str:
        return self.pending_name or self.name or os.path.basename(self.cwd) or "claude"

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


def read_claude_sessions() -> list[Session]:
    out = []
    for f in paths.SESSIONS_DIR.glob("*.json"):
        try:
            d = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        pid = d.get("pid")
        if not isinstance(pid, int) or d.get("kind", "interactive") != "interactive" or not _alive(pid):
            continue
        out.append(Session(
            pid=pid,
            session_id=d.get("sessionId", ""),
            cwd=d.get("cwd", ""),
            name=d.get("name") or "",
            status=d.get("status", "idle"),
            started_at=(d.get("startedAt") or 0) / 1000,
            status_updated_at=(d.get("statusUpdatedAt") or d.get("updatedAt") or 0) / 1000,
        ))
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
    try:
        return json.loads((paths.EVENTS_DIR / f"{session_id}.json").read_text())
    except (OSError, ValueError):
        return None


def derive_state(status: str, status_updated_at: float, event: dict | None,
                 seen_at: float | None) -> str:
    """Pure: the sidebar state of one session.

    - permission: the last hook event is a permission/elicitation prompt
    - working: Claude says it is busy
    - waiting: idle and finished after you last looked at it
    - idle: idle and you have seen it since it finished
    """
    ev_name = (event or {}).get("event")
    ev_ts = float((event or {}).get("ts") or 0)
    if ev_name == "Notification" and _is_permission(event):
        # A denied prompt ends without a later hook; trust the session file if it moved on.
        if not (status == "idle" and status_updated_at > ev_ts + 2):
            return PERMISSION
    if status != "idle":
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
