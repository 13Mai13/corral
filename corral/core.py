"""The tmux side: one `corral` session, a main window with the sidebar and a stage, and
every Claude session parked in its own hidden window until it is swapped onto the stage.
"""

import fcntl
import functools
import json
import math
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from . import paths, store, tmux
from .layout import queue_key
from .sessions import (
    PERMISSION,
    SHELLS,
    WORKING,
    Session,
    activity,
    attach_panes,
    attach_transcripts,
    derive_state,
    input_is_empty,
    may_be_stuck,
    moved,
    ordered,
    read_claude_sessions,
    read_event,
)
from .tmux import Pane

CC = paths.TMUX_SESSION


@dataclass
class World:
    panes: list[Pane]
    sessions: list[Session]  # live Claude sessions inside corral, stable order
    outside: list[Session]  # live Claude sessions in other tmux sessions
    ui: dict

    @property
    def sidebar(self) -> Pane | None:
        return next((p for p in self.panes if p.session == CC and p.role == "sidebar"), None)

    @property
    def stage(self) -> Pane | None:
        sb = self.sidebar
        if not sb:
            return None
        return next(
            (p for p in self.panes if p.session == CC and p.window == sb.window and p.id != sb.id), None
        )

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
        event = read_event(s.session_id)
        s.state = derive_state(s.status, s.status_updated_at, event, seen)
        s.reporting = event is not None
        if s.state == WORKING:  # since it started; its transcript keeps moving while it works
            s.state_since = s.status_updated_at
            s.doing = activity(event)
        elif s.state == PERMISSION:
            s.asking = (event or {}).get("message") or ""
            s.asked_at = float((event or {}).get("ts") or 0)
        s.pending_name = ui["renames"].get(s.pane.id)
        (inside if s.pane.session == CC else outside).append(s)
    inside = ordered(inside, ui.get("order", []), ui.get("pins", []))
    pins, notes = set(ui.get("pins", [])), ui.get("notes", {})
    for s in inside:
        s.pinned = s.session_id in pins
        s.note = notes.get(s.session_id, "")
    attach_transcripts(inside)
    for s in inside:  # done / idle: since the last activity
        s.state_since = s.state_since or s.last_active
    return World(panes=panes, sessions=inside, outside=outside, ui=ui)


# ---- one pane move at a time --------------------------------------------------------
#
# The sidebar and corral-ctl (Alt keys, notification clicks) move panes from different
# processes. Each decides from a look at tmux; if another moved something meanwhile, acting on
# that look undoes it (e.g. the sidebar filling a stage you just switched). So every pane move
# holds one lock, shared by all corral processes, and looks again first.

_held = threading.local()


@contextmanager
def pane_lock() -> Iterator[None]:
    """Hold the pane-move lock (re-entrant within a thread)."""
    if getattr(_held, "depth", 0):
        _held.depth += 1
        try:
            yield
        finally:
            _held.depth -= 1
        return
    paths.STATE_DIR.mkdir(parents=True, exist_ok=True)
    with open(paths.STATE_DIR / "panes.lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        _held.depth = 1
        try:
            yield
        finally:
            _held.depth = 0
            fcntl.flock(f, fcntl.LOCK_UN)


def moves_panes(fn: Callable) -> Callable:
    """For operations that move panes: under the lock, on the panes as they are now."""

    @functools.wraps(fn)
    def wrapper(world: World, *args, **kwargs):
        with pane_lock():
            world.panes = tmux.list_panes()
            here = {p.id for p in world.panes if p.session == CC}
            world.sessions = [s for s in world.sessions if s.pane_id in here]  # gone since the look
            return fn(world, *args, **kwargs)

    return wrapper


# ---- moving panes -------------------------------------------------------------------


MIN_WIDTH = 20


def preferred_width() -> int:
    """The sidebar's width: the one you chose (with < > or by dragging), else the default."""
    return store.load().get("width") or paths.SIDEBAR_WIDTH


def _fit_sidebar(sb_id: str, width: int | None = None) -> None:
    tmux.run("resize-pane", "-t", sb_id, "-x", str(width or preferred_width()))


def _window_width(pane_id: str) -> int:
    out = tmux.run("display-message", "-p", "-t", pane_id, "#{window_width}").strip()
    return int(out) if out.isdigit() else 0


@moves_panes
def resize_sidebar(world: World, step: int) -> None:
    """Widen (step > 0) or narrow the sidebar, and remember the width."""
    sb = world.sidebar
    if not sb or is_zoomed(sb.window):
        return
    room = _window_width(sb.id) - MIN_WIDTH  # leave the stage some room too
    width = max(MIN_WIDTH, min(preferred_width() + step, room))
    with store.update() as ui:
        ui["width"] = width
    _fit_sidebar(sb.id, width)


@moves_panes
def goto(world: World, pane_id: str, focus: bool = True) -> None:
    sb, st = world.sidebar, world.stage
    if not sb or pane_id not in {p.id for p in world.panes if p.session == CC}:
        return  # (a pane that has left corral, e.g. moved out by corral stop, stays where it is)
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


@moves_panes
def keep_sidebar_width(world: World) -> None:
    """Put the sidebar back to its width if a terminal resize changed it (a terminal that
    attaches at another size, or starts tiny and grows). If the window kept its size, you
    dragged the border: that becomes the width. Not in full screen, where it's hidden."""
    sb, st = world.sidebar, world.stage
    if not sb or not st or is_zoomed(sb.window):
        return
    window = _window_width(sb.id)
    want = world.ui.get("width") or paths.SIDEBAR_WIDTH
    dragged = window == world.ui.get("window_width") and sb.width != want
    if dragged and sb.width >= MIN_WIDTH:
        want = sb.width
    if (want, window) != (world.ui.get("width"), world.ui.get("window_width")):
        with store.update() as ui:
            ui["window_width"] = window
            if want != paths.SIDEBAR_WIDTH or ui.get("width"):
                ui["width"] = want
        world.ui["width"], world.ui["window_width"] = ui["width"], window
    if sb.width != want:
        _fit_sidebar(sb.id, want)


def set_stage_title(name: str) -> None:
    tmux.run("set-option", "-t", CC, "@cc_stage", name)


def move_session(world: World, session_id: str, step: int) -> None:
    """Move a session up (step=-1) or down (step=1) in the list. The order is saved, so
    Alt+1…9 follow it and it survives restarts (resumed sessions keep their id)."""
    ids = moved([s.session_id for s in world.sessions], session_id, step)
    with store.update() as ui:
        ui["order"] = ids
    world.ui["order"] = ids


def mark_stuck(world: World, after_minutes: float) -> None:
    """Flag working sessions with no activity for `after_minutes` (0: never)."""
    now = time.time()
    for s in world.sessions:
        s.stuck = may_be_stuck(s.state, s.last_active, now, after_minutes * 60)


def set_quiet(minutes: float | None) -> float:
    """Do not disturb for `minutes` (None: off). Returns when it ends (0: off)."""
    until = time.time() + minutes * 60 if minutes else 0
    with store.update() as ui:
        ui["quiet_until"] = until
    return until


def toggle_pin(world: World, session_id: str) -> bool:
    """Pin a session to the top (or unpin it). Returns whether it's pinned now."""
    with store.update() as ui:
        pins = [p for p in ui.get("pins", []) if p != session_id]
        pinned = session_id not in ui.get("pins", [])
        ui["pins"] = pins + [session_id] if pinned else pins
    world.ui["pins"] = ui["pins"]
    return pinned


def set_note(session_id: str, note: str) -> None:
    """Keep a one-line note on a session (an empty note removes it)."""
    note = " ".join(note.split())
    with store.update() as ui:
        notes = ui.setdefault("notes", {})
        if note:
            notes[session_id] = note
        else:
            notes.pop(session_id, None)


@moves_panes
def goto_index(world: World, n: int) -> None:
    if 1 <= n <= len(world.sessions):
        goto(world, world.sessions[n - 1].pane_id)


@moves_panes
def back(world: World) -> None:
    prev = world.ui.get("previous")
    if prev and world.by_pane(prev):
        goto(world, prev)


def _stage_index(world: World) -> int:
    st = world.stage
    return next((i for i, s in enumerate(world.sessions) if st and s.pane_id == st.id), -1)


@moves_panes
def next_waiting(world: World, step: int = 1) -> None:
    """Go through the attention queue: whoever has waited longest first (step=1), or back
    (step=-1). From a session that isn't in the queue, start at its first (or last)."""
    queue = sorted((s for s in world.sessions if s.needs_you), key=queue_key)
    if not queue:
        return
    st = world.stage
    here = next((i for i, s in enumerate(queue) if st and s.pane_id == st.id), None)
    if here is None:  # start at the front (or the back)
        here = -1 if step > 0 else 0
    goto(world, queue[(here + step) % len(queue)].pane_id)  # alone in the queue: stays put


@moves_panes
def cycle(world: World, step: int) -> None:
    """Put the next (step=1) or previous (step=-1) session on the stage, wrapping."""
    order = world.sessions
    if not order:
        return
    cur = _stage_index(world)
    if cur < 0:
        cur = -1 if step > 0 else 0
    goto(world, order[(cur + step) % len(order)].pane_id)


@moves_panes
def focus_stage(world: World) -> None:
    st = world.stage
    if st:
        tmux.run("select-window", "-t", st.window)
        tmux.run("select-pane", "-t", st.id)


def is_zoomed(window: str) -> bool:
    return tmux.run("display-message", "-p", "-t", window, "#{window_zoomed_flag}").strip() == "1"


@moves_panes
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


@moves_panes
def focus_sidebar(world: World) -> None:
    sb = world.sidebar
    if sb:
        tmux.run("select-window", "-t", sb.window)
        if is_zoomed(sb.window):
            tmux.run("resize-pane", "-Z", "-t", sb.window)
        tmux.run("select-pane", "-t", sb.id)


@moves_panes
def toggle_focus(world: World, active: str = "") -> None:
    """Sidebar ⇄ stage: from the sidebar go to the stage, from anywhere else to the sidebar."""
    active = active or tmux.run("display-message", "-p", "#{pane_id}").strip()
    sb = world.sidebar
    if sb and active == sb.id:
        focus_stage(world)
    else:
        focus_sidebar(world)


def popup_title(text: str) -> str:
    """A tmux popup title is a format, where `#(…)` runs a command: double every `#` so
    session names (yours or Claude's generated ones) are only ever text."""
    return f" {text.replace('#', '##')} "


def open_popup(title: str, *ctl_args: str) -> None:
    import subprocess

    subprocess.Popen(
        [
            "tmux",
            "display-popup",
            "-E",
            "-w",
            "80%",
            "-h",
            "70%",
            "-T",
            popup_title(title),
            *ctl_cmd(*ctl_args),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


@moves_panes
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
    new = tmux.run(
        "split-window", "-h", "-d", "-t", sb.id, "-P", "-F", "#{pane_id}", *ctl_cmd("placeholder")
    ).strip()
    if new:
        tmux.run("set-option", "-p", "-t", new, "@cc_role", "placeholder")
        _fit_sidebar(sb.id)
    set_stage_title("")


KEEP_SESSION = "claude"  # where running agents go when corral stops or is uninstalled


def release(panes: list[str]) -> None:
    """Move these panes out of corral into a plain tmux session (KEEP_SESSION), where they
    keep running. Starting corral again can move them back in (see adopt)."""
    if not panes:
        return
    with pane_lock():  # the sidebar mustn't swap them around meanwhile
        created = not _has_session(KEEP_SESSION)
        if created:  # a detached session to hold them; it starts with one throwaway window
            tmux.run("new-session", "-d", "-s", KEEP_SESSION)
        for pane in panes:
            tmux.run("break-pane", "-d", "-s", pane, "-t", f"{KEEP_SESSION}:")
        if created:
            tmux.run("kill-window", "-t", f"{KEEP_SESSION}:^")


def _has_session(name: str) -> bool:
    return subprocess.run(["tmux", "has-session", "-t", f"={name}"], capture_output=True).returncode == 0


def stop() -> int | None:
    """Close corral, leaving every agent running in KEEP_SESSION. Returns how many were
    moved, or None if corral isn't running."""
    if not _has_session(CC):
        return None
    with pane_lock():
        world = snapshot()
        release([s.pane_id for s in world.sessions])
        tmux.run("kill-session", "-t", f"={CC}")
    return len(world.sessions)


def adoptable(world: World) -> list[Session]:
    """Agents in tmux sessions nobody is attached to: ones you probably lost track of."""
    return [s for s in world.outside if s.pane and not s.pane.attached]


@moves_panes
def adopt(world: World, force: bool = False) -> int:
    """Pull agents out of detached tmux sessions into corral, one hidden window each. Only
    once you've said yes (see offer_adoption), unless `force` (corral-ctl adopt)."""
    if not force and (os.environ.get("CORRAL_NO_ADOPT") or world.ui.get("adopt") is not True):
        return 0
    n = 0
    for s in adoptable(world):
        tmux.run("break-pane", "-d", "-s", s.pane.id, "-t", f"{CC}:")
        n += 1
    return n


def offer_adoption(ask: Callable[[str], str]) -> None:
    """The first time corral finds agents in detached tmux sessions, list them and ask
    before moving them in. The answer is kept: yes moves them in now and from then on."""
    world = snapshot()
    found = adoptable(world)
    if world.ui.get("adopt") is not None or os.environ.get("CORRAL_NO_ADOPT") or not found:
        return
    home = os.path.expanduser("~")
    listed = "\n".join(
        f"  • {s.display_name}  (tmux session {s.pane.session}, {s.cwd.replace(home, '~', 1)})" for s in found
    )
    try:
        answer = ask(
            f"corral found {len(found)} Claude session(s) in tmux sessions nobody is attached to:\n"
            f"{listed}\nMove them into corral, now and whenever it finds more? [Y/n] "
        )
    except (EOFError, KeyboardInterrupt):
        return  # no answer: ask again next time
    yes = answer.strip().lower() in ("", "y", "yes")
    with store.update() as ui:
        ui["adopt"] = yes
    if yes:
        adopt(snapshot())


@moves_panes
def cleanup(world: World, ever_claude: set[str]) -> None:
    """Close panes in corral whose Claude exited and left a bare shell behind, and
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
    if sb and keep and sb.width != preferred_width() and not is_zoomed(sb.window):
        _fit_sidebar(sb.id)  # (in full screen the hidden sidebar reports 1 column: leave it)


@moves_panes
def reconcile(world: World) -> None:
    """Undo hand-made changes that would confuse corral: the main window holds the sidebar
    and the stage only, so any other pane there (split off by hand) gets its own window.
    Nothing is closed."""
    sb, st = world.sidebar, world.stage
    if not sb or is_zoomed(sb.window):
        return
    extra = [p.id for p in world.panes if p.window == sb.window and p.id not in (sb.id, st and st.id)]
    for pane in extra:
        tmux.run("break-pane", "-d", "-s", pane)
    if extra:
        _fit_sidebar(sb.id)


def kill(pane_id: str) -> None:
    tmux.run("kill-pane", "-t", pane_id)


def new_session(directory: str, name: str = "", resume: str = "", show: bool = True, prompt: str = "") -> str:
    """Start Claude in a hidden window (or continue session `resume`), then put it on stage."""
    shell = os.environ.get("SHELL", "/bin/zsh")
    args = ["new-window", "-d", "-t", f"{CC}:", "-c", directory, "-P", "-F", "#{pane_id}"]
    for k, v in os.environ.items():
        if k.startswith(paths.SETTING_PREFIXES):
            args += ["-e", f"{k}={v}"]
    # Claude's flags go in as real arguments ("$@"), so no shell has to split or quote them.
    flags = (["--resume", resume] if resume else []) + (["-n", name] if name else [])
    flags += [prompt] if prompt else []  # Claude's first message, sent on start
    args += [shell, "-lc", f'exec {agent_command()} "$@"', "agent", *flags]
    pane = tmux.run(*args).strip()
    if pane and show:
        goto(snapshot(), pane)
    return pane


def agent_command() -> str:
    """The agent to start, as shell words: CORRAL_AGENT_CMD (default `claude`). Read when a
    session starts, so tests and `corral --demo` can swap in a stand-in."""
    words = shlex.split(paths.setting("AGENT_CMD", "claude"))
    return " ".join(shlex.quote(w) for w in words) or "claude"


def resume(session_id: str, directory: str, show: bool = True) -> str:
    """Continue a closed session where it left off (same id, same directory).

    A session that is already running is never started twice: two Claudes writing one
    transcript would garble it. If it runs inside corral it is put on stage instead."""
    if any(s.session_id == session_id for s in read_claude_sessions()):
        w = snapshot()
        s = next((s for s in w.sessions if s.session_id == session_id), None)
        if s and show:
            goto(w, s.pane_id)
        return s.pane_id if s else ""
    return new_session(directory, resume=session_id, show=show)


def restart(world: World, pane_id: str, timeout: float = 10.0) -> str:
    """Stop an agent and start it again on the same conversation (claude --resume), in the
    same folder and the same place in the list, back on stage if it was. Returns the new pane."""
    s = world.by_pane(pane_id)
    if s is None:
        return ""
    on_stage = bool(world.stage and world.stage.id == pane_id)
    ids = [x.session_id for x in world.sessions]
    with store.update() as ui:  # its place doesn't depend on when the new process starts
        ui["order"] = ids + [sid for sid in ui.get("order", []) if sid not in ids]
    kill(pane_id)
    # resume() won't start a session that's still running, so wait for the old process to go.
    end = time.time() + timeout
    while _alive(s.pid) and time.time() < end:
        time.sleep(0.05)
    if _alive(s.pid):  # it won't go: never run two copies of one conversation
        return ""
    return new_session(s.cwd, resume=s.session_id, show=on_stage)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def clone_name(name: str, taken: set[str]) -> str:
    """'api fix' → 'api fix 2' (or the next free number); 'api fix 2' → 'api fix 3'."""
    base, _, last = name.rpartition(" ")
    if not (base and last.isdigit()):
        base = name
    n = 2
    while f"{base} {n}" in taken:
        n += 1
    return f"{base} {n}"


def clone(world: World, pane_id: str) -> str:
    """A new agent in the same folder, with the same agent command, named after this one.
    A fresh conversation (not a copy of this one); it goes on stage."""
    s = world.by_pane(pane_id)
    if s is None:
        return ""
    name = clone_name(s.display_name, {x.display_name for x in world.sessions})
    return new_session(s.cwd, name=name)


def restore(entries: list[dict]) -> int:
    """Resume a batch of sessions in their saved order; the first one goes on stage.

    The list is ordered by start time, but agents take different times to start, so the
    restored order is written down as the arranged order (like Shift+J/K would)."""
    ids = [e["id"] for e in entries]
    with store.update() as ui:
        ui["order"] = ids + [sid for sid in ui.get("order", []) if sid not in ids]
    n = 0
    for e in entries:
        if resume(e["id"], e["cwd"], show=n == 0):
            n += 1
    return n


# ---- names --------------------------------------------------------------------------


def request_rename(pane_id: str, name: str) -> None:
    name = " ".join(name.split())
    if not name:
        return
    with store.update() as ui:
        ui["renames"][pane_id] = name


def send_to_agent(pane_id: str, text: str) -> None:
    """Give this agent a message as soon as it's idle with an empty prompt (see deliver)."""
    with store.update() as ui:
        ui.setdefault("to_agent", {})[pane_id] = text


def deliver(world: World) -> None:
    """Paste waiting messages into agents that are idle with an empty prompt box, and send.
    Pasted (not typed), so a message of several lines arrives as one."""
    waiting = dict(world.ui.get("to_agent") or {})
    done = []
    for pane_id, text in waiting.items():
        s = world.by_pane(pane_id)
        if s is None:
            if not any(p.id == pane_id for p in world.panes):
                done.append(pane_id)  # that agent is gone
            continue
        if (
            s.status not in ("idle", "shell")
            or s.state == PERMISSION
            or not input_is_empty(tmux.capture(pane_id))
        ):
            continue
        buffer = f"corral-{pane_id.lstrip('%')}"
        tmux.run("load-buffer", "-b", buffer, "-", input=text)
        tmux.run("paste-buffer", "-p", "-d", "-b", buffer, "-t", pane_id)
        time.sleep(0.15)
        tmux.run("send-keys", "-t", pane_id, "Enter")
        done.append(pane_id)
    if done:
        with store.update() as ui:
            for pane_id in done:
                ui.setdefault("to_agent", {}).pop(pane_id, None)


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
    exe = str(Path(sys.executable).with_name("corral-ctl"))
    if not os.path.exists(exe):
        exe = shutil.which("corral-ctl") or "corral-ctl"
    env = [f"{k}={v}" for k, v in os.environ.items() if k.startswith(paths.SETTING_PREFIXES)]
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
    for parent in paths.PROJECT_DIRS:
        try:
            subdirs = sorted(Path(parent).iterdir())
        except OSError:
            continue
        for d in subdirs:
            if d.is_dir() and not d.name.startswith("."):
                seen.setdefault(str(d), None)
    return list(seen)
