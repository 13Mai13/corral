"""The sidebar: a Textual app in the left pane of the corral main window."""

import os
import re
import shlex
import shutil
import subprocess
import time

from rich.text import Text
from textual import events, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.command import CommandPalette, DiscoveryHit, Hit, Hits, Provider
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Input, Label, Static

from . import attention, config, core, friendly, github, gitstate, keys, paths, recover, review, store, tmux
from .cost import CostTracker, header_amount
from .gitstate import label
from .layout import PINNED, SHOWS, SORTS, Group, Item, group_of, layout, shared_checkouts, sort_key, tags
from .sessions import (
    IDLE,
    PERMISSION,
    WAITING,
    WORKING,
    Session,
    how_long,
    read_claude_sessions,
)

SORT_NAMES = {"needs you": "needs you first", "recent": "recent first", "spend": "spend first"}
LEGEND = Text.assemble(
    ("🟢 work ", "grey70"), ("🟡 done ", "grey70"), ("🔴 asks ", "grey70"), ("⚪ idle", "grey70")
)
STATE_WORDS = {  # what the row's second line says, and its colour
    PERMISSION: ("asks", "red"),
    WORKING: ("working", "green"),
    WAITING: ("done", "yellow"),
    IDLE: ("idle", "grey58"),
}
ICONS = {WORKING: "🟢", PERMISSION: "🔴", WAITING: "🟡", IDLE: "⚪"}  # 🔴: blocked until you answer
ROW_HEIGHT = 2
LOOK_FRESH = 300  # seconds: a saved look older than this is stale (corral was off), not a restart


def state_of_row(s: Session, now: float) -> tuple[str, str, str]:
    """(icon, "word 3m", style) for a row. "May be stuck" counts from the last activity."""
    if s.stuck:
        return "🟠", f"quiet {how_long(now - s.last_active)}", "dark_orange"
    word, style = STATE_WORDS.get(s.state, ("idle", "grey58"))
    return ICONS.get(s.state, "⚪"), f"{word} {how_long(now - s.state_since)}", style


THRESHOLDS = (80, 95)


def bar(fraction: float, width: int) -> Text:
    width = max(width, 4)
    filled = min(int(round(fraction * width)), width)
    color = "red" if fraction >= 0.9 else "yellow" if fraction >= 0.7 else "green"
    t = Text("▓" * filled, style=color)
    t.append("░" * (width - filled), style="grey37")
    return t


# The script is fixed; title and text are passed as arguments, so text from outside (PR and
# issue titles) can never become AppleScript. Never format them into the script itself.
NOTIFY_SCRIPT = [
    "-e", "on run argv",
    "-e", "display notification (item 3 of argv) with title (item 2 of argv) sound name (item 1 of argv)",
    "-e", "end run",
]  # fmt: skip
QUIET_SCRIPT = [
    "-e", "on run argv",
    "-e", "display notification (item 3 of argv) with title (item 2 of argv)",
    "-e", "end run",
]  # fmt: skip


def _as_text(value: str) -> str:
    """terminal-notifier reads a value starting with - or \\ as something else: keep it text."""
    return "\u200b" + value if value.startswith(("-", "\\")) else value


def notify_argv(
    title: str,
    text: str,
    open_cmd: str | None,
    notifier: str | None,
    activate: str | None = None,
    sound: str = "Submarine",
) -> list[str]:
    """The notification command. With terminal-notifier, clicking it runs `open_cmd` (and
    brings the terminal forward); without, a plain macOS notification."""
    if not notifier:
        return ["osascript", *(NOTIFY_SCRIPT if sound else QUIET_SCRIPT), sound, title, text]
    argv = [notifier, "-title", _as_text(title), "-message", _as_text(text)]
    if sound:
        argv += ["-sound", _as_text(sound)]
    if open_cmd:
        argv += ["-execute", open_cmd]
        if activate:
            argv += ["-activate", activate]
    return argv


def open_command(pane: str) -> list[str] | None:
    """corral-ctl show <pane>, for a pane id like %12; None for anything else."""
    return core.ctl_cmd("show", pane) if re.fullmatch(r"%[0-9]+", pane) else None


def notify_mac(title: str, text: str, pane: str | None = None, sound: str = "Submarine") -> None:
    """A desktop notification. Given the session's pane, clicking it opens that session
    (needs terminal-notifier; without it, the notification just can't be clicked)."""
    cmd = open_command(pane) if pane else None
    argv = notify_argv(
        title,
        text,
        shlex.join(cmd) if cmd else None,
        shutil.which("terminal-notifier"),
        os.environ.get("__CFBundleIdentifier"),  # noqa: SIM112 (macOS names it so) the terminal app
        sound,
    )
    subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Rows(Static):
    """The session list. Drawn as text so a refresh never moves the cursor.

    Rows are sessions, or folder headers when grouped (see layout.py). `pos` is the row
    under the cursor; `cursor` and `set_cursor` speak in sessions (their place in the order)."""

    branch_prs: dict[str, str] = {}  # "owner/repo@branch" → "#12 ❌" (see App._check_branch_prs)

    def __init__(self) -> None:
        super().__init__(id="rows")
        self.sessions: list[Session] = []
        self.rows: list[Item | Group] = []
        self.pos = 0
        self.grouped = False
        self.collapsed: set[str] = set()
        self.compact = False  # one line per session (d)
        self.marked: set[str] = set()  # session ids marked with m, for bulk close / restart
        self.show = "all"  # status filter (Shift+F), see layout.SHOWS
        self.sort = "your order"  # sort mode (Shift+S), see layout.SORTS
        self.stage_id: str | None = None
        self.costs: dict[str, float] = {}
        self.search = ""

    def set_data(self, sessions: list[Session], stage_id: str | None, costs: dict[str, float]) -> None:
        cur = self.current
        self.sessions, self.stage_id, self.costs = sessions, stage_id, costs
        self.marked &= {s.session_id for s in sessions}  # a closed session can't stay marked
        self.relayout(keep=cur)

    def relayout(self, keep: Session | None = None) -> None:
        """Rebuild the rows, keeping the cursor on the same session (or header) when it's still there."""
        held = self.rows[self.pos] if 0 <= self.pos < len(self.rows) else None
        self.rows = layout(
            self.sessions, self.grouped, self.collapsed, self.show, sort_key(self.sort, self.costs)
        )
        target = None
        if keep is not None:
            target = next(
                (
                    i
                    for i, r in enumerate(self.rows)
                    if isinstance(r, Item) and r.session.pane_id == keep.pane_id
                ),
                None,
            )
        elif isinstance(held, Group):
            target = next(
                (i for i, r in enumerate(self.rows) if isinstance(r, Group) and r.name == held.name), None
            )
        if target is not None:
            self.pos = target
        self.pos = max(0, min(self.pos, len(self.rows) - 1))
        self.refresh()

    @property
    def current(self) -> Session | None:
        row = self.rows[self.pos] if 0 <= self.pos < len(self.rows) else None
        return row.session if isinstance(row, Item) else None

    @property
    def current_group(self) -> Group | None:
        row = self.rows[self.pos] if 0 <= self.pos < len(self.rows) else None
        return row if isinstance(row, Group) else None

    @property
    def cursor(self) -> int:
        """The selected session's place in the order; on a header, just before its first session."""
        for row in self.rows[self.pos :]:
            if isinstance(row, Item):
                return row.number - 1 - (0 if row is self.rows[self.pos] else 1)
        return len(self.sessions) - 1

    def move(self, d: int, wrap: bool = True) -> None:
        if self.rows:
            n = len(self.rows)
            self.pos = (self.pos + d) % n if wrap else max(0, min(self.pos + d, n - 1))
            self.refresh()

    def set_cursor(self, i: int) -> None:
        """Select session i (its place in the order), opening its group if it was collapsed."""
        if not self.sessions:
            return
        s = self.sessions[max(0, min(i, len(self.sessions) - 1))]
        self.collapsed.discard(group_of(s))
        self.relayout(keep=s)

    def toggle_group(self, name: str) -> None:
        self.collapsed.symmetric_difference_update({name})
        self.relayout()

    @property
    def page(self) -> int:
        """How many sessions fit on screen."""
        return max(self.size.height // ROW_HEIGHT, 1)

    def is_match(self, s: Session) -> bool:
        return keys.matches(self.search, s.display_name, os.path.basename(s.cwd), s.note)

    def find(self, step: int, start: int | None = None) -> int | None:
        """Index of the next session matching the search, wrapping."""
        n = len(self.sessions)
        start = self.cursor if start is None else start
        for k in range(1, n + 1):
            i = (start + k * step) % n
            if self.is_match(self.sessions[i]):
                return i
        return None

    def heights(self) -> list[int]:
        if self.compact:
            return [1 for _ in self.rows]
        return [(ROW_HEIGHT + bool(r.session.note)) if isinstance(r, Item) else 1 for r in self.rows]

    def render(self) -> Text:
        w = max(self.size.width, 10)
        out = Text()
        if not self.sessions:
            out.append(
                "\n  🐓 The corral is empty.\n  n  start a session\n  u  recover a closed one\n",
                style="grey62",
            )
            return out
        if not self.rows:  # a filter matched nothing
            empty = {"needs you": "nobody needs you right now", "working": "nobody is working right now"}
            out.append(
                f"\n  {empty.get(self.show, 'nothing to show')}\n  F switches the filter\n", style="grey62"
            )
            return out
        now = time.time()
        for i, row in enumerate(self.rows):
            if isinstance(row, Group):
                out.append_text(self.render_group(row, i == self.pos, w))
            else:
                out.append_text(self.render_session(row, i == self.pos, w, now))
        return out

    def render_group(self, g: Group, selected: bool, w: int) -> Text:
        line = Text(style="on grey30" if selected else "")
        fold = "" if g.name == PINNED else ("▸ " if g.collapsed else "▾ ")
        line.append(fold + g.name, style="bold grey85")
        line.append(f" · {g.count}", style="grey58")
        if g.collapsed and g.needs_you:
            line.append(f" · {g.needs_you} needs you", style="bold yellow")
        line.pad_right(w - line.cell_len)
        line.truncate(w)
        line.append("\n")
        return line

    def render_session(self, item: Item, selected: bool, w: int, now: float) -> Text:
        if self.compact:
            return self.render_compact(item, selected, w, now)
        s = item.session
        on_stage = s.pane_id == self.stage_id
        row_style = "on grey30" if selected else ("on #1d2b3a" if on_stage else "")
        name_style = "bold yellow" if s.needs_you else ("bold cyan" if on_stage else "")
        l1 = Text(style=row_style)
        l1.append("✓" if s.session_id in self.marked else ("▶" if on_stage else " "), style="bold cyan")
        l1.append(f"{item.number:>2} ", style="grey62")
        icon, said, style = state_of_row(s, now)
        l1.append(icon + " ")
        if s.pinned:
            l1.append("📌")
        name = s.display_name[: max(w - 7, 3)]
        if self.search and self.is_match(s):
            name_style = (name_style + " underline").strip()
        l1.append(name, style=name_style)
        if s.shared:
            l1.append(" ⚠", style="bold yellow")
        if comments := len(review.cached(s.cwd)):
            l1.append(f" 💬 {comments}", style="bold magenta")
        l1.pad_right(w - l1.cell_len)
        l1.truncate(w)
        l2 = Text(style=row_style)
        l2.append("      ")
        l2.append(f"{said} · ", style=style)
        if s.doing:  # while working, what it's doing matters more than spend and folder
            l2.append(s.doing, style="grey70")
        else:
            cost = self.costs.get(s.session_id, 0.0)
            if cost >= 0.005:
                l2.append(f"${cost:,.2f} · ", style="grey70")
            if pr := self.branch_pr(s):  # before the folder: what it needs matters more than its name
                l2.append(f"{pr} ", style="bold")
            l2.append(label(os.path.basename(s.cwd) or s.cwd, s.git), style="grey50")
            if s.shared:  # another agent edits the same files: n, then w gives one its own worktree
                l2.append(" ⚠ shared", style="bold yellow")
            if s.shell_running:
                l2.append(" · shell", style="grey50")
        l2.pad_right(w - l2.cell_len)
        l2.truncate(w)
        out = Text()
        out.append_text(l1)
        out.append("\n")
        out.append_text(l2)
        out.append("\n")
        if s.note:  # a third line: the note, with its #tags picked out
            l3 = Text(style=row_style)
            l3.append("      📝 ", style="grey58")
            for word in s.note.split(" "):
                l3.append(word + " ", style="bold magenta" if tags(word) else "grey70")
            l3.truncate(w)
            l3.pad_right(w - l3.cell_len)
            out.append_text(l3)
            out.append("\n")
        return out

    def render_compact(self, item: Item, selected: bool, w: int, now: float) -> Text:
        """One line: marker, number, icon, name, then the state and for how long."""
        s = item.session
        on_stage = s.pane_id == self.stage_id
        row_style = "on grey30" if selected else ("on #1d2b3a" if on_stage else "")
        icon, said, style = state_of_row(s, now)
        tail = f" {said}"
        line = Text(style=row_style)
        line.append("✓" if s.session_id in self.marked else ("▶" if on_stage else " "), style="bold cyan")
        line.append(f"{item.number:>2} ", style="grey62")
        line.append(icon + " ")
        room = max(w - line.cell_len - len(tail) - (2 if s.pinned else 0), 3)
        if s.pinned:
            line.append("📌")
        name_style = "bold yellow" if s.needs_you else ("bold cyan" if on_stage else "")
        line.append(s.display_name[:room], style=name_style)
        if s.shared:
            line.append(" ⚠", style="bold yellow")
        line.pad_right(w - line.cell_len - len(tail))
        line.append(tail, style=style)
        line.truncate(w)
        line.append("\n")
        return line

    def branch_pr(self, s: Session) -> str:
        """`#12 ❌`: the PR of the session's branch, from the last GitHub check (never asks git)."""
        state, root = gitstate.cached(s.cwd), gitstate.cached_root(s.cwd)
        repo = gitstate.cached_github_repo(root) if root else None
        return self.branch_prs.get(f"{repo}@{state.branch}", "") if state and repo else ""

    def on_click(self, event: events.Click) -> None:
        off = event.get_content_offset(self)
        if off is None:
            return
        y = off.y
        for i, h in enumerate(self.heights()):
            if y < h:
                self.pos = i
                self.refresh()
                if self.current_group:
                    self.toggle_group(self.current_group.name)
                else:
                    self.app.action_open()
                return
            y -= h


class CorralCommands(Provider):
    """The command palette's entries: every sidebar action, with the key that does it."""

    def _command(self, action: str):
        return lambda: getattr(self.app, f"do_{action}")()

    async def discover(self) -> Hits:
        for e in keys.palette_entries(self.app.keymap):
            yield DiscoveryHit(f"{e.title}  ({e.key})", self._command(e.action), help=f"key: {e.key}")

    async def search(self, query: str) -> Hits:
        matcher = self.matcher(query)
        for e in keys.palette_entries(self.app.keymap):
            text = f"{e.title}  ({e.key})"
            score = matcher.match(text)
            if score > 0:
                yield Hit(score, matcher.highlight(text), self._command(e.action), help=f"key: {e.key}")


class Prompt(ModalScreen[str | None]):
    DEFAULT_CSS = """
    Prompt { align: center middle; }
    Prompt > Vertical { width: 90%; height: auto; border: round $accent; padding: 0 1; background: $surface; }
    """
    BINDINGS = [Binding("escape", "cancel", show=False)]
    AUTO_FOCUS = "#in"  # the app sets AUTO_FOCUS = None for its list; this dialog types into its box

    def __init__(self, title: str, value: str = "") -> None:
        super().__init__()
        self.title_text, self.value = title, value

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(self.title_text, markup=False)
            yield Input(value=self.value, id="in")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value)

    def action_cancel(self) -> None:
        self.dismiss(None)


class Confirm(ModalScreen[bool]):
    DEFAULT_CSS = """
    Confirm { align: center middle; }
    Confirm > Vertical { width: 100%; height: auto; border: round $accent; padding: 0 1; background: $surface; }
    Confirm.danger > Vertical { border: round red; }
    """
    BINDINGS = [
        Binding("y", "yes", show=False),
        Binding("enter,space", "soft_yes", show=False),
        Binding("n,escape", "no", show=False),
    ]

    def __init__(self, text: str, yes: str = "kill", no: str = "cancel", danger: bool = True) -> None:
        super().__init__(classes="danger" if danger else "")
        self.text, self.yes_label, self.no_label, self.danger = text, yes, no, danger

    def action_soft_yes(self) -> None:
        """Enter / Space confirm only harmless questions; closing a session needs `y`."""
        if not self.danger:
            self.dismiss(True)

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(self.text, markup=False)  # session names are text, never markup
            yield Label(f"[b]y[/b] {self.yes_label}   [b]n[/b] {self.no_label}")

    def action_yes(self) -> None:
        self.dismiss(True)

    def action_no(self) -> None:
        self.dismiss(False)


HELP = """\
[b]Sidebar[/b]
 j k ↑ ↓    move
 J K        move session down/up
 Space ⏎    open on stage
 f          open full screen
 Tab        next waiting
 ⇧Tab       previous waiting
 b          back to previous
 n          new session
 v          preview (stage stays)
 e          what it changed (diff)
 W          worktrees: remove finished ones
 G          group by folder on/off
 s          pin to the top / unpin
 R          restart (same conversation)

 c          clone: new agent, same folder
 m          mark (x, R act on all marked)
 t          note (#words are tags)
 a          send TOAGENT: comments to the agent
 D          do not disturb for an hour / end
 < >        narrower / wider sidebar
 d          compact / expanded rows
 ;          command palette: find any action
 F          filter: needs you, working, idle
 S          sort: needs you, recent, spend
 u          recover closed
 U          usage: days, weeks, months
 g          GitHub: reviews, comments
 p          my open PRs: CI, reviews
 r          rename
 x          close (asks)
 Q          stop corral (agents keep running)
 /          find
 Esc        clear find
 ?          this help

[b]Anywhere in corral[/b]
 ⌥Space     sidebar ⇄ stage
 ⌥Tab       next waiting
 ⌥. ⌥,      next / prev session
 ⌥z         full screen on/off
 ⌥u         recover closed
 ⌥g         GitHub
 ⌥1…9       session N

[dim]j/k scroll · any key closes[/dim]"""


class Help(ModalScreen[None]):
    DEFAULT_CSS = """
    Help { align: center middle; }
    Help > VerticalScroll { width: 100%; height: 100%; border: round $accent; padding: 0 1; background: $surface; }
    """

    def compose(self) -> ComposeResult:
        with VerticalScroll():
            yield Static(HELP)

    def on_key(self, event: events.Key) -> None:
        event.stop()
        if event.key in ("j", "down"):
            self.query_one(VerticalScroll).scroll_relative(y=1)
        elif event.key in ("k", "up"):
            self.query_one(VerticalScroll).scroll_relative(y=-1)
        else:
            self.dismiss(None)


class FindLine(Input):
    """The `/` line at the bottom: filters as you type."""

    BINDINGS = [Binding("escape", "cancel", show=False), Binding("ctrl+c", "cancel", show=False)]

    def __init__(self) -> None:
        super().__init__(id="findline")

    def action_cancel(self) -> None:
        self.app.close_find(cancelled=True)

    def on_key(self, event: events.Key) -> None:
        if event.key == "backspace" and not self.value:  # backspace on empty leaves
            event.stop()
            event.prevent_default()
            self.app.close_find(cancelled=True)


class Sidebar(App):
    CSS = """
    Screen { background: $background; }
    #header { height: 3; padding: 0 1; }
    #rows { height: 1fr; }
    #legend { height: 1; padding: 0 1; }
    #hint { height: 2; color: $text-muted; padding: 0 1; }
    #findrow { height: 1; display: none; }
    #findrow.active { display: block; }
    #findprefix { width: 1; color: $accent; }
    #findline { border: none; height: 1; padding: 0; background: $background; width: 1fr; }
    """
    ENABLE_COMMAND_PALETTE = False
    AUTO_FOCUS = None
    HINT = "␣ open  f full  n new  u recover\nr rename  x close  /find  ?help"
    status_problems: list[str] = []  # setup problems that blind the status (see _check_setup)
    last_states: dict[str, str] | None = None  # session id → state at the last tick (see attention)
    announced: dict[str, str]  # session id → the last event notified (see attention)
    _looked_at = 0.0  # when last_states was last saved
    settings: config.Config = config.Config()  # yours from config.toml, once mounted
    keymap: dict[str, str] = keys.KEYMAP  # yours from keys.toml, once mounted

    def __init__(self) -> None:
        super().__init__()
        self.crashed: BaseException | None = None
        self.git_busy = False  # a refresh_git worker is running
        self.tracker = CostTracker(paths.PROJECTS_DIR)
        self.ever_claude: set[str] = set()
        self.world: core.World | None = None
        self.gone_since: dict[str, float] = {}
        self.search_origin = 0
        self.last_search = ""
        self.msg_timer = None

    def _handle_exception(self, error: Exception) -> None:
        # Remember the error and exit quietly; main() logs it and restarts the sidebar,
        # instead of Textual printing a screen-filling traceback into the pane.
        self.crashed = error
        super()._handle_exception(error)

    def _fatal_error(self) -> None:
        self._close_messages_no_wait()

    def compose(self) -> ComposeResult:
        yield Static(id="header")
        yield Rows()
        yield Static(
            LEGEND,
            id="legend",
        )
        yield Static(self.HINT, id="hint")
        with Horizontal(id="findrow"):
            yield Static("/", id="findprefix")
            yield FindLine()

    def on_mount(self) -> None:
        self.announced = {}
        self._check_setup()
        custom = keys.load()
        self.keymap = custom.sidebar
        self.settings = config.load()
        review.remember_marker(self.settings.review.marker)
        bad = [name for name, problems in (("keys.toml", custom.problems), ("config.toml", self.settings.problems))
               if problems]  # fmt: skip
        if bad:
            self.flash(f"{' and '.join(bad)}: see corral doctor", timeout=8.0, style="bold yellow")
        ui = store.load()
        self.rows.grouped, self.rows.collapsed = bool(ui.get("grouped")), set(ui.get("collapsed") or [])
        self.rows.show = ui.get("show") if ui.get("show") in SHOWS else "all"
        self.rows.sort = ui.get("sort") if ui.get("sort") in SORTS else "your order"
        self.rows.compact = bool(ui.get("compact"))
        w = core.snapshot()
        if core.adopt(w):
            time.sleep(0.2)
            w = core.snapshot()
        offer = self._remember_last_open(w)
        self.tick()
        if offer and not w.sessions:
            self._offer_restore(offer)
        self.set_interval(paths.TICK, self.tick)
        self.set_interval(10.0, self.refresh_cost)
        self.refresh_cost()
        if github.available():
            self.set_timer(3.0, self.refresh_github)  # let the sidebar draw first
            self.set_interval(github.POLL_SECONDS, self.refresh_github)

    # ---- periodic work --------------------------------------------------------------

    def tick(self) -> None:
        w = core.snapshot()
        for s in w.sessions:  # from the cache only: git is asked in the background (refresh_git)
            s.git = gitstate.cached(s.cwd)
        stale = sorted({s.cwd for s in w.sessions if gitstate.stale(s.cwd)})
        if stale and not self.git_busy:
            self.git_busy = True
            self.refresh_git(stale)
        self.ever_claude |= {s.pane_id for s in w.sessions}
        core.cleanup(w, self.ever_claude)
        core.reconcile(w)
        if not w.stage or (w.stage.role == "placeholder" and w.sessions):
            core.refill(w)
            w = core.snapshot()
        core.keep_sidebar_width(w)
        self._mark_seen(w)
        self._record_open(w)
        core.apply_renames(w)
        core.deliver(w)
        st = w.stage
        stage_s = w.by_pane(st.id) if st else None
        core.set_stage_title(stage_s.display_name if stage_s else "")
        core.mark_stuck(w, self.settings.agents.stuck_after)
        shared = shared_checkouts(w.sessions, gitstate.cached_root)
        for s in w.sessions:
            s.shared = s.session_id in shared
        self.world = w
        self._announce(w, st.id if st else None)
        total, per_session, ready = self.tracker.snapshot()
        if self.settings.cost.show != "dollars":
            per_session = {}  # no $ on the rows either
        self.query_one(Rows).branch_prs = w.ui.get("branch_prs") or {}
        self.query_one(Rows).set_data(w.sessions, st.id if st else None, per_session)
        self._draw_legend()
        self._draw_header(total, ready)
        self._check_cap(total, ready)

    def _announce(self, w: core.World, stage: str | None) -> None:
        """A desktop notification for each session that just finished in the background."""
        if self.last_states is None:  # just started: carry on from where the last sidebar was
            saved = w.ui.get("looked") or {}
            fresh = time.time() - float(saved.get("at") or 0) < LOOK_FRESH
            self.last_states = dict(saved.get("states") or {}) if fresh else {}
        events = attention.to_notify(
            self.last_states, w.sessions, stage, self.settings.notifications, self.announced
        )
        states = {s.session_id: attention.state_key(s) for s in w.sessions}
        if states != self.last_states or self._looked_at < time.time() - 60:
            with store.update() as ui:  # so a restarted sidebar neither repeats nor misses an event
                ui["looked"] = {"at": time.time(), "states": states}
            self._looked_at = time.time()
        self.last_states = states
        self.announced = {k: v for k, v in self.announced.items() if k in states}  # (closed ones go)
        if events or w.ui.get("held"):  # (held ones go out as a summary once it's over)
            self._send(events)

    def _send(self, events: list[attention.Notification]) -> None:
        """Every notification goes through here, so do not disturb can hold them back."""
        with store.update() as ui:
            quiet = float(ui.get("quiet_until") or 0)
            send, ui["held"] = attention.hold_or_send(events, time.time(), quiet, list(ui.get("held") or []))
        for title, text, pane in send:
            notify_mac(title, text, pane, self.settings.notifications.sound)  # a click opens `pane`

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

    # ---- recovery -------------------------------------------------------------------

    def _remember_last_open(self, w: core.World) -> list[dict]:
        """Keep what was open when corral last went away (a reboot, a killed tmux), for `u`
        and for the offer on start. Returns the entries that can be brought back."""
        live = {s.session_id for s in read_claude_sessions()}  # anywhere, not just tmux
        offer = recover.restorable(w.ui.get("open", []), live)
        if offer:
            with store.update() as ui:
                ui["last_open"] = offer
        return offer

    def _record_open(self, w: core.World) -> None:
        now = time.time()
        entries = recover.next_open(
            w.ui.get("open", []), recover.open_entries(w.sessions), self.gone_since, now
        )
        if entries != w.ui.get("open"):
            with store.update() as ui:
                ui["open"] = entries
            w.ui["open"] = entries

    def _offer_restore(self, entries: list[dict]) -> None:
        names = "\n".join(f" • {e.get('name') or os.path.basename(e['cwd'])}" for e in entries[:12])
        more = f"\n   … and {len(entries) - 12} more" if len(entries) > 12 else ""

        def done(yes: bool | None) -> None:
            if yes:
                n = core.restore(entries)
                self.flash(f"brought back {n} session{'s' * (n != 1)}")
                self.tick()

        self.push_screen(
            Confirm(
                f"Reopen what you had\nopen last time?\n{names}{more}\n",
                yes="yes",
                no="no (u later)",
                danger=False,
            ),
            done,
        )

    @work(thread=True, group="git")
    def refresh_git(self, folders: list[str]) -> None:
        """Ask git about these folders, off the UI thread (a slow repo must never freeze the keys)."""
        try:
            for cwd in folders:
                gitstate.git_state(cwd)
                review.scan(cwd, self.settings.review.marker)  # TOAGENT: comments in its changes
        finally:
            self.git_busy = False

    @work(thread=True, exclusive=True)
    def refresh_cost(self) -> None:
        self.tracker.refresh()

    @work(thread=True, exclusive=True, group="github")
    def refresh_github(self) -> None:
        """Every CORRAL_GH_POLL seconds: fetch what needs you on GitHub, store it for the
        badge and the `g` popup, and announce what's new (once per new activity)."""
        items = github.fetch()
        if items is None:
            return
        with store.update() as ui:
            gh = ui.setdefault("gh", {})
            opened = gh.get("opened", {})
            new = github.to_notify(github.pending(items, opened), set(gh.get("notified", [])))
            live_ids = {i.id for i in items}
            gh["items"] = github.to_dicts(items)
            gh["opened"] = {k: v for k, v in opened.items() if k in live_ids}
            gh["notified"] = sorted(
                {i.key for i in items} & (set(gh.get("notified", [])) | {i.key for i in new})
            )
            gh["checked_at"] = time.time()
        if new and self.settings.notifications.github:
            self._send([(*github.summary(new), None)])
        self._check_my_prs()
        self._check_branch_prs()

    def _check_branch_prs(self) -> None:
        """The open PR of each session's branch (not the default branch), for its row."""
        from . import mine

        found = {}
        for s in list(self.world.sessions if self.world else []):
            state, root = gitstate.cached(s.cwd), gitstate.cached_root(s.cwd)
            if not state or not root or state.branch in gitstate.DEFAULT_BRANCHES:
                continue
            repo = gitstate.github_repo(root)
            key = f"{repo}@{state.branch}"
            if repo and key not in found:
                pr = mine.branch_pr(repo, state.branch)
                found[key] = mine.short(pr) if pr else ""
        with store.update() as ui:
            ui["branch_prs"] = found

    def _check_my_prs(self) -> None:
        """Your open PRs: a notification when one's CI fails or passes, or it's approved or gets
        changes requested (once per change; PRs seen for the first time aren't news)."""
        from . import mine

        prs = mine.fetch()
        if prs is None:
            return
        with store.update() as ui:
            before = dict(ui.get("my_prs") or {})
            ui["my_prs"] = {p.key: p.state for p in prs}
        events = mine.changes(before, prs)
        if events and self.settings.notifications.github:
            self._send([(title, text, None) for title, text in events])

    def _draw_header(self, total: float, ready: bool) -> None:
        width = max(self.size.width - 2, 10)
        cap = paths.DAILY_CAP
        frac = total / cap if cap else 0
        t = Text()
        t.append("Claude today", style="bold")
        show = self.settings.cost.show  # dollars (an estimate), tokens, or none
        amount = header_amount(show, total, cap, self.tracker.tokens, ready)
        t.append(" " * max(width - 12 - len(amount), 1))
        t.append(amount, style="red bold" if frac >= 0.9 else "yellow" if frac >= 0.7 else "")
        if show == "dollars":  # the bar measures dollars against the cap
            t.append("\n")
            t.append_text(bar(frac, width))
        t.append_text(self._github_line())
        t.append_text(self._quiet_line())
        silent = len(attention.not_reporting(self.world.sessions, time.time())) if self.world else 0
        if line := attention.degraded_line(self.status_problems, silent):
            t.append("\n" + line, style="bold yellow")
        self.query_one("#header", Static).update(t)

    @work(thread=True)
    def _check_setup(self) -> None:
        """Once, in the background (asking `claude` takes a moment): is anything keeping the
        sessions' status from reaching corral? Shown in the header until fixed."""
        from . import doctor

        probe = doctor.Probe()
        self.status_problems = doctor.status_problems([doctor.check_jq(probe), doctor.check_plugin(probe)])

    def _quiet_line(self) -> Text:
        """`🔕 quiet until 15:30` while do not disturb is on."""
        until = float((self.world.ui.get("quiet_until") if self.world else 0) or 0)
        if until <= time.time():
            return Text()
        clock = time.strftime("%H:%M", time.localtime(until))
        return Text.assemble("\n", (f"🔕 quiet until {clock}", "bold"), ("  D to end", "grey50"))

    def _github_line(self) -> Text:
        """`🔔 3 on GitHub  g` under the bar, once the first check has run."""
        gh = (self.world.ui.get("gh") if self.world else None) or {}
        if not gh.get("checked_at"):
            return Text()
        n = len(github.pending(github.from_dicts(gh.get("items", [])), gh.get("opened", {})))
        if n:
            return Text.assemble("\n", (f"🔔 {n} on GitHub", "bold yellow"), ("  g to see", "grey50"))
        return Text("\n🔔 GitHub: all clear", style="grey50")

    def _check_cap(self, total: float, ready: bool) -> None:
        if not ready or not paths.DAILY_CAP or self.settings.cost.show != "dollars":
            return
        day = self.tracker.day.strftime("%Y-%m-%d")
        pct = total / paths.DAILY_CAP * 100
        done = set(self.world.ui["notified"].get(day, [])) if self.world else set()
        due = [t for t in THRESHOLDS if pct >= t and t not in done]
        if not due:
            return
        if self.settings.notifications.spend:
            self._send(
                [("Claude spend", f"${total:,.2f} of ${paths.DAILY_CAP:,.0f} today ({pct:.0f}%)", None)]
            )
        with store.update() as ui:
            ui["notified"] = {day: sorted(done | set(due))}

    # ---- keys -----------------------------------------------------------------------

    def on_key(self, event: events.Key) -> None:
        if len(self.screen_stack) > 1 or isinstance(self.focused, Input):
            return
        ch = event.character
        key = ch if ch and len(ch) == 1 and ch.isprintable() and ch != " " else event.key
        action = keys.action_for(key, self.keymap)
        if action is None:
            return
        event.stop()
        event.prevent_default()
        getattr(self, f"do_{action}")()

    def flash(self, text: str, timeout: float | None = 3.0, style: str = "") -> None:
        """Show a message in the hint area for a few seconds."""
        if self.msg_timer:
            self.msg_timer.stop()
            self.msg_timer = None
        self.query_one("#hint", Static).update(Text(text, style=style))
        if timeout:
            self.msg_timer = self.set_timer(timeout, self._clear_flash)

    def _clear_flash(self) -> None:
        self.msg_timer = None
        self.query_one("#hint", Static).update(self.HINT)

    @property
    def rows(self) -> Rows:
        return self.query_one(Rows)

    def do_down(self) -> None:
        self.rows.move(1)

    def do_up(self) -> None:
        self.rows.move(-1)

    def do_move_down(self) -> None:
        self._move_session(1)

    def do_move_up(self) -> None:
        self._move_session(-1)

    def _move_session(self, step: int) -> None:
        s = self.rows.current
        if s and self.world:
            core.move_session(self.world, s.session_id, step)
            self.tick()  # the cursor follows the session

    def do_open(self) -> None:
        g = self.rows.current_group
        if g:  # on a folder header: fold or unfold it
            self.rows.toggle_group(g.name)
            self._save_grouping()
        else:
            self.action_open()

    def do_restart(self) -> None:
        marked = self.marked_sessions()
        if marked:  # restart every marked session, with one question
            targets = [(m.pane_id, m.display_name) for m in marked]

            def restart_all(yes: bool | None) -> None:
                if yes:
                    self.rows.marked.clear()
                    self.flash(f"restarting {len(targets)} sessions…")
                    self.restart_many_in_background(targets)

            n = len(targets)
            self.push_screen(
                Confirm(f"Restart {n} sessions?\nEach resumes its own conversation.\n", yes="restart all"),
                restart_all,
            )
            return
        s = self.rows.current
        if not s:
            return
        pane, name = s.pane_id, s.display_name

        def done(yes: bool | None) -> None:
            if yes:
                self.flash(f"restarting {name}…")
                self.restart_in_background(pane, name)

        self.push_screen(
            Confirm(f"Restart “{name}”?\nIt stops and resumes the same conversation.\n", yes="restart"), done
        )

    @work(thread=True, group="restart")
    def restart_many_in_background(self, targets: list[tuple[str, str]]) -> None:
        """One after another, each waiting for its old process (core.restart): never two copies."""
        stuck = [name for pane, name in targets if not core.restart(core.snapshot(), pane)]
        if stuck:
            self.call_from_thread(
                self.flash, f"not restarted (didn't stop in time): {', '.join(stuck)}", style="red"
            )

    @work(thread=True, group="restart")
    def restart_in_background(self, pane: str, name: str) -> None:
        """Off the UI thread: restart waits for the old process to exit (up to 10 s)."""
        if self.world and not core.restart(self.world, pane):
            self.call_from_thread(self.flash, f"{name} didn't stop in time; not restarted", style="red")

    def do_clone(self) -> None:
        s = self.rows.current
        if s and self.world:
            core.clone(self.world, s.pane_id)
            self.tick()

    def do_pin(self) -> None:
        s = self.rows.current
        if s and self.world:
            core.toggle_pin(self.world, s.session_id)
            self.tick()  # the list reorders; the cursor stays on the session

    def do_group(self) -> None:
        self.rows.grouped = not self.rows.grouped
        self.rows.relayout(keep=self.rows.current)
        self._save_grouping()

    def do_filter(self) -> None:
        self.rows.show = SHOWS[(SHOWS.index(self.rows.show) + 1) % len(SHOWS)]
        self.rows.relayout(keep=self.rows.current)
        self._save_grouping()
        self._draw_legend()

    def do_sort(self) -> None:
        self.rows.sort = SORTS[(SORTS.index(self.rows.sort) + 1) % len(SORTS)]
        self.rows.relayout(keep=self.rows.current)
        self._save_grouping()
        self._draw_legend()

    def _draw_legend(self) -> None:
        """The legend, or the active filter / sort: a changed list must never look like the usual one."""
        legend = self.query_one("#legend", Static)
        show, sort = self.rows.show, self.rows.sort
        shown = sum(1 for r in self.rows.rows if isinstance(r, Item))
        total = len(self.rows.sessions)
        sorted_as = SORT_NAMES.get(sort, sort)
        if show == "all" and sort == "your order":
            legend.update(LEGEND)
        elif sort == "your order":
            legend.update(Text(f"showing: {show} · {shown} of {total} · F", style="bold yellow"))
        elif show == "all":
            legend.update(Text(f"sorted: {sorted_as} · S", style="bold yellow"))
        else:
            legend.update(Text(f"{show} {shown}/{total} · {sorted_as} · F S", style="bold yellow"))

    def _save_grouping(self) -> None:
        with store.update() as ui:
            ui["grouped"] = self.rows.grouped
            ui["collapsed"] = sorted(self.rows.collapsed)
            ui["show"] = self.rows.show
            ui["sort"] = self.rows.sort
            ui["compact"] = self.rows.compact

    def do_open_full(self) -> None:
        self.action_open_full()

    def do_back(self) -> None:
        if self.world:
            core.back(self.world)
            self.tick()
            self._cursor_to_stage()

    def do_next_waiting(self) -> None:
        self._jump_waiting(1)

    def do_prev_waiting(self) -> None:
        self._jump_waiting(-1)

    def _jump_waiting(self, step: int) -> None:
        rows = self.rows
        n = len(rows.sessions)
        for k in range(1, n + 1):
            i = (rows.cursor + k * step) % n
            if rows.sessions[i].needs_you:
                rows.set_cursor(i)
                return
        self.flash("nothing is waiting for you")

    def _cursor_to_stage(self) -> None:
        ids = [s.pane_id for s in self.rows.sessions]
        if self.rows.stage_id in ids:
            self.rows.set_cursor(ids.index(self.rows.stage_id))

    def do_new(self) -> None:
        core.open_popup("new Claude session", "new-popup")

    def do_my_prs(self) -> None:
        if not github.available():
            self.flash("GitHub is off: needs `gh` (logged in) and CORRAL_GH_POLL > 0")
            return
        core.open_popup("my PRs", "my-prs-popup")

    def do_usage(self) -> None:
        core.open_popup("usage", "usage")  # the last days, weeks and months

    def do_github(self) -> None:
        if not github.available():
            self.flash("GitHub is off: needs `gh` (logged in) and CORRAL_GH_POLL > 0")
            return
        core.open_popup("GitHub", "github-popup")

    def do_worktrees(self) -> None:
        s = self.rows.current
        if s:  # corral's worktrees of its repo: remove finished ones (never with work in them)
            core.open_popup("worktrees", "worktrees", s.cwd)

    def do_changes(self) -> None:
        s = self.rows.current
        if s:  # what it changed: its branch, its edits, its new files, in a popup
            core.open_popup(f"changes: {s.display_name}", "changes", s.cwd)

    def do_preview(self) -> None:
        s = self.rows.current
        if s:  # its screen in a popup; the stage stays as it is
            core.open_popup(f"preview: {s.display_name}", "preview", s.pane_id)

    def do_recover(self) -> None:
        core.open_popup("sessions", "recover-popup")

    def do_rename(self) -> None:
        self.action_rename()

    def do_kill(self) -> None:
        self.action_kill()

    def do_quit(self) -> None:
        """Stop corral (asks first). Agents keep running in a plain tmux session."""

        def done(yes: bool | None) -> None:
            if yes:  # from tmux, since stopping closes this sidebar too
                tmux.run("run-shell", "-b", shlex.join(core.ctl_cmd("stop")))

        text = f"Stop corral?\nAgents keep running in tmux session `{core.KEEP_SESSION}`.\n"
        self.push_screen(Confirm(text, yes="stop", danger=False), done)

    def do_help(self) -> None:
        self.push_screen(Help())

    def do_wider(self) -> None:
        if self.world:
            core.resize_sidebar(self.world, +2)

    def do_narrower(self) -> None:
        if self.world:
            core.resize_sidebar(self.world, -2)

    def do_density(self) -> None:
        self.rows.compact = not self.rows.compact
        self.rows.refresh()
        self._save_grouping()

    def do_palette(self) -> None:
        if not CommandPalette.is_open(self):
            self.push_screen(CommandPalette(providers=[CorralCommands], placeholder="type a command…"))

    def do_quiet(self) -> None:
        """Do not disturb for an hour, or end it (held notifications then come as one summary)."""
        quiet = float(store.load().get("quiet_until") or 0) > time.time()
        core.set_quiet(None if quiet else 60)
        self.flash("notifications on" if quiet else "🔕 quiet for an hour · D to end it")
        self.tick()

    def do_review(self) -> None:
        """Send the session's TOAGENT: comments to its agent, after showing what will go."""
        s = self.rows.current
        if not s:
            return
        marker = self.settings.review.marker
        found = review.scan(s.cwd, marker)
        if not found:
            self.flash(f"no {marker} comments in this session's changes")
            return
        pane, name = s.pane_id, s.display_name
        listed = "\n".join(f"{c.path}:{c.line}\n  {c.text}" for c in found[:4])
        more = f"\n…and {len(found) - 4} more" if len(found) > 4 else ""
        n = len(found)

        def done(yes: bool | None) -> None:
            if yes:
                core.send_to_agent(pane, review.message(found, marker))
                self.flash(f"💬 sent to “{name}” when its prompt is free")

        question = f"Send {n} comment{'s' * (n != 1)} to “{name}”?\n{listed}{more}\n"
        self.push_screen(Confirm(question, yes="send", danger=False), done)

    def do_note(self) -> None:
        s = self.rows.current
        if not s:
            return
        sid = s.session_id

        def done(text: str | None) -> None:
            if text is not None:
                core.set_note(sid, text)
                self.tick()

        self.push_screen(
            Prompt(f"Note for “{s.display_name}” (#words are tags; empty removes it)", s.note), done
        )

    def do_mark(self) -> None:
        s = self.rows.current
        if s:
            self.rows.marked.symmetric_difference_update({s.session_id})
            self.rows.refresh()

    def marked_sessions(self) -> list[Session]:
        return [s for s in self.rows.sessions if s.session_id in self.rows.marked]

    def do_cancel(self) -> None:
        if self.rows.marked:
            self.rows.marked.clear()
            self.rows.refresh()
        if self.rows.search:
            self.rows.search = ""
            self.rows.refresh()
        self._clear_flash()

    # ---- find -----------------------------------------------------------------------

    def do_search(self) -> None:
        self.search_origin = self.rows.cursor
        self.last_search = self.rows.search
        line = self.query_one(FindLine)
        line.value = ""
        self.query_one("#findrow").add_class("active")
        self.query_one("#hint").display = False
        line.focus()

    def close_find(self, cancelled: bool = False) -> None:
        if cancelled:
            self.rows.search = self.last_search
            self.rows.set_cursor(self.search_origin)
        self.query_one("#findrow").remove_class("active")
        self.query_one("#hint").display = True
        self.set_focus(None)

    def on_input_changed(self, event: Input.Changed) -> None:
        if not isinstance(event.input, FindLine):
            return
        rows = self.rows
        rows.search = event.value
        if event.value:
            i = rows.find(1, start=self.search_origin - 1)
            rows.set_cursor(i if i is not None else self.search_origin)
        rows.refresh()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if not isinstance(event.input, FindLine):
            return
        self.close_find()
        if event.value and self.rows.find(1, start=self.rows.cursor - 1) is None:
            self.flash(f"no session matches “{event.value}”", style="red")

    # ---- actions --------------------------------------------------------------------

    def action_open(self) -> None:
        s = self.rows.current
        if s and self.world:
            core.goto(self.world, s.pane_id)
            self.tick()

    def action_open_full(self) -> None:
        s = self.rows.current
        if s and self.world:
            core.goto(self.world, s.pane_id)
            core.zoom(core.snapshot(), on=True)

    def action_rename(self) -> None:
        s = self.rows.current
        if not s:
            return
        pane_id = s.pane_id

        def done(name: str | None) -> None:
            if name and name.strip():
                core.request_rename(pane_id, name)
                self.tick()

        self.push_screen(Prompt("Rename session", s.display_name), done)

    def action_kill(self) -> None:
        marked = self.marked_sessions()
        if marked:  # close every marked session, with one question
            panes = [m.pane_id for m in marked]

            def close_all(yes: bool | None) -> None:
                if yes:
                    for pane in panes:
                        core.kill(pane)
                    self.rows.marked.clear()
                    self.tick()

            n = len(panes)
            self.push_screen(
                Confirm(f"Close {n} sessions?\nu brings them back.\n", yes="close all"), close_all
            )
            return
        s = self.rows.current
        if not s:
            return
        pane_id = s.pane_id

        def done(yes: bool | None) -> None:
            if yes:
                core.kill(pane_id)
                self.tick()

        self.push_screen(Confirm(f"Close “{s.display_name}”?\nu brings it back.\n", yes="close"), done)


def main() -> int:
    """Run the sidebar. After a crash it logs the error and restarts, so the sidebar
    doesn't just vanish; after three crashes in a minute it stops and waits for you."""
    crashes: list[float] = []
    while True:
        app = Sidebar()
        app.run()
        error = getattr(app, "crashed", None)
        if not error:
            return app.return_code or 0
        log = friendly.log_crash(error, "corral sidebar")
        print(friendly.explain(error, "corral's sidebar", log))
        now = time.time()
        crashes = [t for t in crashes if now - t < 60] + [now]
        if len(crashes) >= 3:
            try:
                input("\n   It crashed 3 times in a minute. Press Enter to try again.")
            except (EOFError, KeyboardInterrupt):
                return 1
            crashes = []
        else:
            print("   Restarting the sidebar…")
            time.sleep(2)


if __name__ == "__main__":
    main()
