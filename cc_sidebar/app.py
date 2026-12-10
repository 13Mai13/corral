"""The sidebar: a Textual app in the left pane of the `cc` main window."""

import os
import subprocess
import time

from rich.text import Text
from textual import events, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, Label, Static

from . import core, paths, store
from .cost import CostTracker
from .sessions import IDLE, PERMISSION, WAITING, WORKING, Session, ago

ICONS = {WORKING: "🟢", PERMISSION: "🟡", WAITING: "🟡", IDLE: "⚪"}
ROW_HEIGHT = 2
THRESHOLDS = (80, 95)


def bar(fraction: float, width: int) -> Text:
    width = max(width, 4)
    filled = min(int(round(fraction * width)), width)
    color = "red" if fraction >= 0.9 else "yellow" if fraction >= 0.7 else "green"
    t = Text("▓" * filled, style=color)
    t.append("░" * (width - filled), style="grey37")
    return t


def notify_mac(title: str, text: str) -> None:
    script = f'display notification "{text}" with title "{title}" sound name "Submarine"'
    subprocess.Popen(["osascript", "-e", script], stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


class Rows(Static):
    """The session list. Drawn as text so a refresh never moves the cursor."""

    def __init__(self) -> None:
        super().__init__(id="rows")
        self.sessions: list[Session] = []
        self.cursor = 0
        self.stage_id: str | None = None
        self.costs: dict[str, float] = {}

    def set_data(self, sessions: list[Session], stage_id: str | None,
                 costs: dict[str, float]) -> None:
        cur = self.current
        self.sessions, self.stage_id, self.costs = sessions, stage_id, costs
        if cur:  # keep the cursor on the same session when rows come and go
            ids = [s.pane_id for s in sessions]
            if cur.pane_id in ids:
                self.cursor = ids.index(cur.pane_id)
        self.cursor = max(0, min(self.cursor, len(sessions) - 1))
        self.refresh()

    @property
    def current(self) -> Session | None:
        return self.sessions[self.cursor] if 0 <= self.cursor < len(self.sessions) else None

    def move(self, d: int) -> None:
        if self.sessions:
            self.cursor = (self.cursor + d) % len(self.sessions)
            self.refresh()

    def render(self) -> Text:
        w = max(self.size.width, 10)
        out = Text()
        if not self.sessions:
            out.append("\n  No sessions yet.\n  Press n to start one.\n", style="grey62")
            return out
        now = time.time()
        for i, s in enumerate(self.sessions):
            on_stage = s.pane_id == self.stage_id
            selected = i == self.cursor
            row_style = "on grey30" if selected else ("on #1d2b3a" if on_stage else "")
            name_style = "bold yellow" if s.needs_you else ("bold cyan" if on_stage else "")
            l1 = Text(style=row_style)
            l1.append("▶" if on_stage else " ", style="bold cyan")
            l1.append(f"{i + 1:>2} ", style="grey62")
            l1.append(ICONS.get(s.state, "⚪") + " ")
            l1.append(s.display_name[: max(w - 7, 3)], style=name_style)
            l1.pad_right(w - l1.cell_len)
            l1.truncate(w)
            l2 = Text(style=row_style)
            l2.append("      ")
            if s.state == PERMISSION:
                l2.append("asks permission · ", style="yellow")
            elif s.state == WORKING:
                l2.append("working · ", style="green")
            else:
                l2.append(f"{ago(s.last_active, now)} · ", style="grey58")
            cost = self.costs.get(s.session_id, 0.0)
            if cost >= 0.005:
                l2.append(f"${cost:,.2f} · ", style="grey70")
            l2.append(os.path.basename(s.cwd) or s.cwd, style="grey50")
            if s.shell_running:
                l2.append(" · shell", style="grey50")
            l2.pad_right(w - l2.cell_len)
            l2.truncate(w)
            out.append_text(l1)
            out.append("\n")
            out.append_text(l2)
            out.append("\n")
        return out

    def on_click(self, event: events.Click) -> None:
        off = event.get_content_offset(self)
        if off is None:
            return
        i = off.y // ROW_HEIGHT
        if 0 <= i < len(self.sessions):
            self.cursor = i
            self.refresh()
            self.app.action_open()


class Prompt(ModalScreen[str | None]):
    DEFAULT_CSS = """
    Prompt { align: center middle; }
    Prompt > Vertical { width: 90%; height: auto; border: round $accent; padding: 0 1; background: $surface; }
    """
    BINDINGS = [Binding("escape", "cancel", show=False)]

    def __init__(self, title: str, value: str = "") -> None:
        super().__init__()
        self.title_text, self.value = title, value

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(self.title_text)
            yield Input(value=self.value, id="in")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value)

    def action_cancel(self) -> None:
        self.dismiss(None)


class Confirm(ModalScreen[bool]):
    DEFAULT_CSS = """
    Confirm { align: center middle; }
    Confirm > Vertical { width: 90%; height: auto; border: round red; padding: 0 1; background: $surface; }
    """
    BINDINGS = [Binding("y", "yes", show=False), Binding("n,escape", "no", show=False)]

    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(self.text)
            yield Label("[b]y[/b] kill   [b]n[/b] cancel")

    def action_yes(self) -> None:
        self.dismiss(True)

    def action_no(self) -> None:
        self.dismiss(False)


class Sidebar(App):
    CSS = """
    Screen { background: $background; }
    #header { height: 3; padding: 0 1; }
    #rows { height: 1fr; }
    #legend { height: 1; padding: 0 1; }
    #hint { height: 2; color: $text-muted; padding: 0 1; }
    """
    BINDINGS = [
        Binding("j,down", "move(1)", show=False),
        Binding("k,up", "move(-1)", show=False),
        Binding("enter", "open", show=False),
        Binding("z", "open_full", show=False),
        Binding("r", "rename", show=False),
        Binding("n", "new", show=False),
        Binding("x", "kill", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.tracker = CostTracker(paths.PROJECTS_DIR)
        self.ever_claude: set[str] = set()
        self.world: core.World | None = None

    def compose(self) -> ComposeResult:
        yield Static(id="header")
        yield Rows()
        yield Static(Text.assemble(("🟢 working ", "grey70"), ("🟡 needs you ", "grey70"),
                                   ("⚪ idle", "grey70")), id="legend")
        yield Static("⏎ open   z full screen  r rename\nn new    x kill   Alt+0 back here", id="hint")

    def on_mount(self) -> None:
        w = core.snapshot()
        if core.adopt(w):
            time.sleep(0.2)
        self.tick()
        self.set_interval(1.0, self.tick)
        self.set_interval(10.0, self.refresh_cost)
        self.refresh_cost()

    # ---- periodic work --------------------------------------------------------------

    def tick(self) -> None:
        w = core.snapshot()
        self.ever_claude |= {s.pane_id for s in w.sessions}
        core.cleanup(w, self.ever_claude)
        if not w.stage or (w.stage.role == "placeholder" and w.sessions):
            core.refill(w)
            w = core.snapshot()
        self._mark_seen(w)
        core.apply_renames(w)
        st = w.stage
        stage_s = w.by_pane(st.id) if st else None
        core.set_stage_title(stage_s.display_name if stage_s else "")
        self.world = w
        total, per_session, ready = self.tracker.snapshot()
        self.query_one(Rows).set_data(w.sessions, st.id if st else None, per_session)
        self._draw_header(total, ready)
        self._check_cap(total, ready)

    def _mark_seen(self, w: core.World) -> None:
        now = time.time()
        live = {s.session_id for s in w.sessions}
        st = w.stage
        stage_s = w.by_pane(st.id) if st else None
        attached = bool(st and st.attached)
        changed = any(sid not in w.ui["seen"] for sid in live) or bool(stage_s and attached)
        if not changed:
            return
        with store.update() as ui:
            seen = {k: v for k, v in ui["seen"].items() if k in live}
            for sid in live:
                seen.setdefault(sid, now)
            if stage_s and attached:
                seen[stage_s.session_id] = now
            ui["seen"] = seen
        w.ui = store.load()

    @work(thread=True, exclusive=True)
    def refresh_cost(self) -> None:
        self.tracker.refresh()

    def _draw_header(self, total: float, ready: bool) -> None:
        width = max(self.size.width - 2, 10)
        cap = paths.DAILY_CAP
        frac = total / cap if cap else 0
        t = Text()
        t.append("Claude today", style="bold")
        amount = f"${total:,.2f} / ${cap:,.0f}" if ready else "counting…"
        t.append(" " * max(width - 12 - len(amount), 1))
        t.append(amount, style="red bold" if frac >= 0.9 else "yellow" if frac >= 0.7 else "")
        t.append("\n")
        t.append_text(bar(frac, width))
        self.query_one("#header", Static).update(t)

    def _check_cap(self, total: float, ready: bool) -> None:
        if not ready or not paths.DAILY_CAP:
            return
        day = self.tracker.day.strftime("%Y-%m-%d")
        pct = total / paths.DAILY_CAP * 100
        done = set(self.world.ui["notified"].get(day, [])) if self.world else set()
        due = [t for t in THRESHOLDS if pct >= t and t not in done]
        if not due:
            return
        notify_mac("Claude spend", f"${total:,.2f} of ${paths.DAILY_CAP:,.0f} today ({pct:.0f}%)")
        with store.update() as ui:
            ui["notified"] = {day: sorted(done | set(due))}

    # ---- actions --------------------------------------------------------------------

    def action_move(self, d: int) -> None:
        self.query_one(Rows).move(d)

    def action_open(self) -> None:
        s = self.query_one(Rows).current
        if s and self.world:
            core.goto(self.world, s.pane_id)
            self.tick()

    def action_open_full(self) -> None:
        s = self.query_one(Rows).current
        if s and self.world:
            core.goto(self.world, s.pane_id)
            core.zoom(core.snapshot(), on=True)

    def action_rename(self) -> None:
        s = self.query_one(Rows).current
        if not s:
            return
        pane_id = s.pane_id

        def done(name: str | None) -> None:
            if name and name.strip():
                core.request_rename(pane_id, name)
                self.tick()

        self.push_screen(Prompt("Rename session", s.display_name), done)

    def action_new(self) -> None:
        subprocess.Popen(["tmux", "display-popup", "-E", "-w", "80%", "-h", "70%",
                          "-T", " new Claude session ", *core.ctl_cmd("new-popup")],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def action_kill(self) -> None:
        s = self.query_one(Rows).current
        if not s:
            return
        pane_id = s.pane_id

        def done(yes: bool | None) -> None:
            if yes:
                core.kill(pane_id)
                self.tick()

        self.push_screen(Confirm(f"Kill “{s.display_name}”?"), done)


def main() -> None:
    Sidebar().run()


if __name__ == "__main__":
    main()
