"""`corral --demo`: corral with fake agents in a throwaway world, no Claude Code needed.

Everything lives in a temp folder: its own tmux server, Claude config folder, corral state
and project folders. Your real sessions, settings and tmux are never touched, and new
sessions started inside the demo are fake agents too (CORRAL_AGENT_CMD).
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

AGENTS = [  # (session name, project folder, seconds a task takes)
    ("api rate limiter", "billing-api", 8),
    ("flaky test hunt", "shop-web", 5),
    ("sidebar plugin", "corral", 3),
    ("blog draft", "blog", 5),
]

CLOSED = [  # sessions from earlier today, to recover with `u`: (title, project folder, replies)
    ("checkout retries", "shop-web", 40),
    ("release notes", "blog", 25),
]

# What the director types into each agent: (agent, first at second, repeat every N seconds or 0, text)
SCRIPT = [
    ("api rate limiter", 0.5, 14, "add a token bucket to the public API"),
    ("sidebar plugin", 1.0, 0, "make the empty state friendlier"),
    ("flaky test hunt", 2.0, 0, "/ask Bash: pytest -x tests/checkout"),
]


class World:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.claude = root / "claude"
        self.state = root / "state"
        self.tmux_dir = root / "tmux"
        self.projects = root / "projects"

    def create(self) -> None:
        for d in (
            self.claude / "sessions",
            self.claude / "projects",
            self.state,
            self.tmux_dir,
            self.projects,
        ):
            d.mkdir(parents=True, exist_ok=True)

    @property
    def env(self) -> dict:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CORRAL_", "CC_SIDEBAR_"))}
        env.pop("TMUX", None)
        env.update(
            CLAUDE_CONFIG_DIR=str(self.claude),
            CORRAL_STATE=str(self.state),
            TMUX_TMPDIR=str(self.tmux_dir),
            CORRAL_AGENT_CMD=f"{sys.executable} -m corral.fakeagent",
            CORRAL_PROJECT_DIRS=str(self.projects),
            CORRAL_NO_ADOPT="1",
            CORRAL_GH_POLL="0",
            CORRAL_CAP="50",
        )
        return env

    @property
    def socket(self) -> Path:
        """The demo server's socket. Always named explicitly: with a missing TMUX_TMPDIR, plain
        `tmux` silently falls back to the default server, which is the user's real one."""
        return self.tmux_dir / f"tmux-{os.getuid()}" / "default"

    def tmux(self, *args: str) -> str:
        cmd = ["tmux", "-S", str(self.socket), *args]
        return subprocess.run(cmd, capture_output=True, text=True, env=self.env).stdout.strip()

    def start_agent(self, name: str, folder: str, work: float) -> str:
        cwd = self.projects / folder
        cwd.mkdir(exist_ok=True)
        cmd = [sys.executable, "-m", "corral.fakeagent", "-n", name, "--work", str(work)]
        return self.tmux("new-window", "-d", "-t", "corral:", "-c", str(cwd), "-P", "-F", "#{pane_id}", *cmd)

    def alive(self) -> bool:
        if not self.socket.exists():  # the demo was stopped (or its folder deleted)
            return False
        cmd = ["tmux", "-S", str(self.socket), "has-session", "-t", "=corral"]
        return subprocess.run(cmd, capture_output=True, env=self.env).returncode == 0

    def type(self, pane: str, text: str) -> None:
        self.tmux("send-keys", "-t", pane, "-l", text)
        self.tmux("send-keys", "-t", pane, "Enter")

    def seed_closed_sessions(self, now: float | None = None) -> None:
        """Closed sessions from earlier today, written before corral starts (so their spend
        is counted from the first refresh, and they're there to recover with `u`). "Earlier
        today" never reaches back into yesterday, in UTC, where the daily total starts."""
        from .cost import utc_day_start
        from .fakeagent import write_closed_session

        now = time.time() if now is None else now
        midnight = utc_day_start(datetime.fromtimestamp(now, UTC)).timestamp()
        for i, (title, folder, replies) in enumerate(CLOSED):
            cwd = self.projects / folder
            cwd.mkdir(exist_ok=True)
            when = max(now - 3600 * (2 + i), midnight + 60 * i)  # a few hours ago, but today
            write_closed_session(self.claude / "projects", str(cwd), f"demo-closed-{i}", title, replies, when)

    def sidebar_screen(self) -> str:
        for line in self.tmux("list-panes", "-a", "-F", "#{pane_id} #{@cc_role}").splitlines():
            if line.endswith(" sidebar"):
                return self.tmux("capture-pane", "-p", "-t", line.split()[0])
        return ""

    def registered(self) -> int:
        return len(list((self.claude / "sessions").glob("*.json")))


def build(root: Path | None = None) -> World:
    world = World(root or Path(tempfile.mkdtemp(prefix="corral-demo-")))
    world.create()
    world.seed_closed_sessions()
    corral = str(Path(sys.executable).with_name("corral"))
    # No terminal for this inner launch: it's a machine call, so first-run setup must not start.
    started = subprocess.run([corral, "--no-attach"], env=world.env, capture_output=True, text=True,
                             stdin=subprocess.DEVNULL)  # fmt: skip
    if started.returncode != 0:
        raise RuntimeError(
            "corral didn't start in the demo world:\n" + (started.stderr or started.stdout).strip()
        )
    panes = {}
    end = time.time() + 15
    for n, (name, folder, work) in enumerate(AGENTS, 1):  # one at a time: the list follows start order
        panes[name] = world.start_agent(name, folder, work)
        while world.registered() < n and time.time() < end:
            time.sleep(0.05)
    while "/ $" not in world.sidebar_screen() and time.time() < end:  # spend counted, sidebar drawn
        time.sleep(0.1)
    (world.root / "panes.json").write_text(json.dumps(panes))
    ctl = str(Path(sys.executable).with_name("corral-ctl"))
    subprocess.run([ctl, "goto", "1"], env=world.env, capture_output=True)  # open on session 1, like Alt+1
    subprocess.run([ctl, "sidebar"], env=world.env, capture_output=True)  # keys go to the sidebar first
    subprocess.Popen(
        [sys.executable, "-m", "corral.demo", "direct", str(world.root)],
        env=world.env, start_new_session=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    end = time.time() + 10
    while "▶ 1 🟢" not in world.sidebar_screen() and time.time() < end:  # the director got going
        time.sleep(0.1)
    return world


def direct(root: Path) -> None:
    """Type the SCRIPT into the agents over time, until the demo's tmux server is gone."""
    world = World(root)  # never creates folders: if the demo is already gone, there's nothing to do
    try:
        panes = json.loads((root / "panes.json").read_text())
    except (OSError, ValueError):
        return
    start = time.time()
    due = {i: first for i, (_, first, _, _) in enumerate(SCRIPT)}
    while world.alive():
        now = time.time() - start
        for i, (agent, _first, every, text) in enumerate(SCRIPT):
            if i in due and now >= due[i]:
                world.type(panes[agent], text)
                if every:
                    due[i] = now + every
                else:
                    del due[i]
        time.sleep(0.25)


def main(argv: list[str]) -> int:
    if not shutil.which("tmux"):
        print("🐓 The demo needs tmux (3.2 or newer), e.g. `brew install tmux`.", file=sys.stderr)
        return 1
    world = build()
    print(f"🐓 demo world: {world.root}")
    if "--no-attach" in argv:
        print(f"   stop it with: TMUX_TMPDIR={world.tmux_dir} tmux kill-server; rm -rf {world.root}")
        return 0
    try:
        subprocess.run(["tmux", "-S", str(world.socket), "attach", "-t", "corral"], env=world.env)
    finally:
        world.tmux("kill-server")
        shutil.rmtree(world.root, ignore_errors=True)
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["direct"]:
        direct(Path(sys.argv[2]))
