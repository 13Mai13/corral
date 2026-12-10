"""The tmux side: one `cc` session, a main window with the sidebar and a stage, and
every Claude session parked in its own hidden window until it is swapped onto the stage.
"""

import json
import math
import os
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import paths, store, tmux
from .sessions import (PERMISSION, SHELLS, Session, attach_panes, attach_transcripts,
                       derive_state, input_is_empty, read_claude_sessions, read_event)
from .tmux import Pane

CC = paths.TMUX_SESSION


@dataclass
class World:
    panes: list[Pane]
    sessions: list[Session]      # live Claude sessions inside `cc`, stable order
    outside: list[Session]       # live Claude sessions in other tmux sessions
    ui: dict

    @property
    def sidebar(self) -> Pane | None:
        return next((p for p in self.panes if p.session == CC and p.role == "sidebar"), None)

    @property
    def stage(self) -> Pane | None:
        sb = self.sidebar
        if not sb:
            return None
        return next((p for p in self.panes
                     if p.session == CC and p.window == sb.window and p.id != sb.id), None)

    def by_pane(self, pane_id: str | None) -> Session | None:
        return next((s for s in self.sessions if s.pane_id == pane_id), None)


def snapshot() -> World:
    ui = store.load()
    panes = tmux.list_panes()
    live = read_claude_sessions()
    attach_panes(live, panes)
    inside, outside = [], []
    for s in live:
        if not s.pane:
            continue
        seen = ui["seen"].get(s.session_id, math.inf)  # first sighting counts as seen
        s.state = derive_state(s.status, s.status_updated_at, read_event(s.session_id), seen)
        s.pending_name = ui["renames"].get(s.pane.id)
        (inside if s.pane.session == CC else outside).append(s)
    inside.sort(key=lambda s: (s.started_at, s.pid))
    attach_transcripts(inside)
    return World(panes=panes, sessions=inside, outside=outside, ui=ui)


# ---- moving panes -------------------------------------------------------------------

def _fit_sidebar(sb_id: str) -> None:
    tmux.run("resize-pane", "-t", sb_id, "-x", str(paths.SIDEBAR_WIDTH))


def goto(world: World, pane_id: str, focus: bool = True) -> None:
    sb, st = world.sidebar, world.stage
    if not sb:
        return
    zoomed = is_zoomed(sb.window)
    if st and st.id == pane_id:
        pass
    elif st is None:
        tmux.run("join-pane", "-d", "-h", "-s", pane_id, "-t", sb.id)
        _fit_sidebar(sb.id)
    else:
        tmux.run("swap-pane", "-d", "-s", pane_id, "-t", st.id)
        if st.role != "placeholder":
            with store.update() as ui:
                ui["previous"] = st.id
    tmux.run("select-window", "-t", sb.window)
    if focus:
        tmux.run("select-pane", "-t", pane_id)
    if zoomed and not is_zoomed(sb.window):  # swapping unzooms; full screen stays full screen
        tmux.run("resize-pane", "-Z", "-t", pane_id)
    s = world.by_pane(pane_id)
    set_stage_title(s.display_name if s else "")


def set_stage_title(name: str) -> None:
    tmux.run("set-option", "-t", CC, "@cc_stage", name)


def goto_index(world: World, n: int) -> None:
    if 1 <= n <= len(world.sessions):
        goto(world, world.sessions[n - 1].pane_id)


def back(world: World) -> None:
    prev = world.ui.get("previous")
    if prev and world.by_pane(prev):
        goto(world, prev)


def next_waiting(world: World) -> None:
    st = world.stage
    order = world.sessions
    cur = next((i for i, s in enumerate(order) if st and s.pane_id == st.id), -1)
    for k in range(1, len(order) + 1):
        s = order[(cur + k) % len(order)]
        if s.needs_you and (not st or s.pane_id != st.id):
            goto(world, s.pane_id)
            return


def is_zoomed(window: str) -> bool:
    return tmux.run("display-message", "-p", "-t", window, "#{window_zoomed_flag}").strip() == "1"


def zoom(world: World, on: bool | None = None) -> None:
    """Full screen for the stage (the sidebar hides), or back. `on=None` toggles."""
    sb, st = world.sidebar, world.stage
    if not sb or not st:
        return
    now = is_zoomed(sb.window)
    want = (not now) if on is None else on
    tmux.run("select-window", "-t", sb.window)
    tmux.run("select-pane", "-t", st.id)
    if want != now:
        tmux.run("resize-pane", "-Z", "-t", st.id)


def focus_sidebar(world: World) -> None:
    sb = world.sidebar
    if sb:
        tmux.run("select-window", "-t", sb.window)
        if is_zoomed(sb.window):
            tmux.run("resize-pane", "-Z", "-t", sb.window)
        tmux.run("select-pane", "-t", sb.id)


def refill(world: World) -> None:
    """Put something on an empty stage: the newest waiting session, else the most
    recently active one, else the placeholder. Focus stays where tmux left it."""
    sb, st = world.sidebar, world.stage
    if not sb or (st and (st.role != "placeholder" or not world.sessions)):
        return
    waiting = [s for s in world.sessions if s.needs_you]
    pool = waiting or world.sessions
    if pool:
        best = max(pool, key=lambda s: s.status_updated_at)
        goto(world, best.pane_id, focus=False)
        return
    ph = next((p for p in world.panes if p.session == CC and p.role == "placeholder"), None)
    if ph:
        goto(world, ph.id, focus=False)
        return
    new = tmux.run("split-window", "-h", "-d", "-t", sb.id, "-P", "-F", "#{pane_id}",
                   *ctl_cmd("placeholder")).strip()
    if new:
        tmux.run("set-option", "-p", "-t", new, "@cc_role", "placeholder")
        _fit_sidebar(sb.id)
    set_stage_title("")


def adopt(world: World) -> int:
    """Pull Claude panes out of detached tmux sessions into `cc`, one hidden window each."""
    if os.environ.get("CC_SIDEBAR_NO_ADOPT"):
        return 0
    n = 0
    for s in world.outside:
        if s.pane and not s.pane.attached:
            tmux.run("break-pane", "-d", "-s", s.pane.id, "-t", f"{CC}:")
            n += 1
    return n


def cleanup(world: World, ever_claude: set[str]) -> None:
    """Close panes in `cc` whose Claude exited and left a bare shell behind, and
    extra placeholders."""
    live = {s.pane_id for s in world.sessions}
    for p in world.panes:
        if p.session != CC or p.role:
            continue
        if p.id in ever_claude and p.id not in live and p.command in SHELLS:
            tmux.run("kill-pane", "-t", p.id)
            ever_claude.discard(p.id)
    st = world.stage
    phs = [p for p in world.panes if p.session == CC and p.role == "placeholder"]
    keep = st.id if st and st.role == "placeholder" else (phs[0].id if phs and not world.sessions else None)
    for p in phs:
        if p.id != keep:
            tmux.run("kill-pane", "-t", p.id)
    sb = world.sidebar
    if sb and keep and sb.width != paths.SIDEBAR_WIDTH:
        _fit_sidebar(sb.id)


def kill(pane_id: str) -> None:
    tmux.run("kill-pane", "-t", pane_id)


def new_session(directory: str, name: str = "") -> str:
    shell = os.environ.get("SHELL", "/bin/zsh")
    args = ["new-window", "-d", "-t", f"{CC}:", "-c", directory, "-P", "-F", "#{pane_id}"]
    if name:
        args += ["-e", f"CC_SESSION_NAME={name}"]
    for k, v in os.environ.items():
        if k.startswith("CC_SIDEBAR_"):
            args += ["-e", f"{k}={v}"]
    args += [shell, "-lc", 'exec claude ${CC_SESSION_NAME:+-n "$CC_SESSION_NAME"}']
    pane = tmux.run(*args).strip()
    if pane:
        goto(snapshot(), pane)
    return pane


# ---- names --------------------------------------------------------------------------

def request_rename(pane_id: str, name: str) -> None:
    name = " ".join(name.split())
    if not name:
        return
    with store.update() as ui:
        ui["renames"][pane_id] = name


def apply_renames(world: World) -> None:
    """Type `/rename <name>` into sessions that are idle with an empty prompt box."""
    pending = dict(world.ui["renames"])
    if not pending:
        return
    done = []
    for pane_id, name in pending.items():
        s = world.by_pane(pane_id)
        if s is None:
            if not any(p.id == pane_id for p in world.panes):
                done.append(pane_id)
            continue
        if s.name == name:
            done.append(pane_id)
            continue
        if s.status not in ("idle", "shell") or s.state == PERMISSION:
            continue
        if not input_is_empty(tmux.capture(pane_id)):
            continue
        tmux.run("send-keys", "-t", pane_id, "-l", f"/rename {name}")
        time.sleep(0.15)
        tmux.run("send-keys", "-t", pane_id, "Enter")
        done.append(pane_id)
    if done:
        renamed = [s.session_id for k in done if (s := world.by_pane(k))]
        with store.update() as ui:
            for k in done:
                ui["renames"].pop(k, None)
            # /rename bumps the session's status time; that is not a finished turn.
            for sid in renamed:
                ui["seen"][sid] = time.time() + 5


# ---- helpers ------------------------------------------------------------------------

def ctl_cmd(*args: str) -> list[str]:
    exe = str(Path(sys.executable).with_name("cc-ctl"))
    if not os.path.exists(exe):
        exe = shutil.which("cc-ctl") or "cc-ctl"
    env = [f"{k}={v}" for k, v in os.environ.items() if k.startswith("CC_SIDEBAR_")]
    return (["env", *env] if env else []) + [exe, *args]


def recent_dirs(limit: int = 200) -> list[str]:
    seen: dict[str, None] = {}
    try:
        lines = paths.HISTORY_FILE.read_text().splitlines()[-5000:]
    except OSError:
        lines = []
    for line in reversed(lines):
        try:
            d = json.loads(line).get("project")
        except ValueError:
            continue
        if d and d not in seen and os.path.isdir(d):
            seen[d] = None
        if len(seen) >= limit:
            break
    code = Path.home() / "code"
    if code.is_dir():
        for d in sorted(code.iterdir()):
            if d.is_dir() and not d.name.startswith("."):
                seen.setdefault(str(d), None)
    return list(seen)
