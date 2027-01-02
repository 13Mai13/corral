"""Every test runs in a throwaway world: its own Claude config folder, corral state folder
and tmux server socket. Set here, before any corral module is imported, because
corral.paths reads these settings at import time. Nothing can touch the real setup."""

import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import pytest

WORLD = Path(tempfile.mkdtemp(prefix="corral-tests-"))
CLAUDE_DIR = WORLD / "claude"
STATE_DIR = WORLD / "state"
CONFIG_DIR = WORLD / "config"
TMUX_DIR = WORLD / "tmux"
BIN = WORLD / "bin"
for d in (CLAUDE_DIR / "sessions", CLAUDE_DIR / "projects", STATE_DIR, CONFIG_DIR, TMUX_DIR, BIN):
    d.mkdir(parents=True, exist_ok=True)

# The real Claude must never start inside tests: a stub that refuses comes first on PATH.
(BIN / "claude").write_text("#!/bin/sh\necho 'tests must not run the real claude' >&2\nexit 97\n")
(BIN / "claude").chmod(0o755)

# Guard: tmux silently falls back to the default server (the developer's real one!) when
# TMUX_TMPDIR points at a folder that doesn't exist. In tests, every tmux call must name a
# server that exists: an explicit -S socket, or an existing TMUX_TMPDIR. Anything else is
# refused and logged, and the test that did it fails (see `no_tmux_escapes`).
REAL_TMUX = shutil.which("tmux") or "tmux"
ESCAPES = WORLD / "tmux-escapes.log"
(BIN / "tmux").write_text(f"""#!/bin/sh
for a in "$@"; do [ "$a" = "-S" ] && exec {REAL_TMUX} "$@"; done
if [ -n "$TMUX_TMPDIR" ] && [ -d "$TMUX_TMPDIR" ]; then exec {REAL_TMUX} "$@"; fi
echo "TMUX_TMPDIR=$TMUX_TMPDIR tmux $*" >> {ESCAPES}
echo "test guard: refused a tmux command that would reach a server outside the test world" >&2
exit 1
""")
(BIN / "tmux").chmod(0o755)

# Fake desktop notifiers: tests never pop real notifications. Each call's arguments are
# recorded, one per line, in NOTIFICATIONS (see the `notifications` fixture).
NOTIFICATIONS = WORLD / "notifications.log"
for notifier in ("osascript", "notify-send"):
    (BIN / notifier).write_text(f"""#!{sys.executable}
import json, sys
with open({str(NOTIFICATIONS)!r}, "a") as f:
    f.write(json.dumps([{notifier!r}, *sys.argv[1:]]) + "\\n")
""")
    (BIN / notifier).chmod(0o755)

# A fake fzf, so pickers behave the same on every machine: it records the list it was
# offered ($FAKE_FZF_LOG) and picks line $FAKE_FZF_PICK (1-based; 0 = Esc), printing what
# real fzf would for the flags corral uses (--print-query, --expect).
FAKE_FZF = f"""#!{sys.executable}
import os, sys
lines = sys.stdin.read().splitlines()
if os.environ.get("FAKE_FZF_LOG"):
    open(os.environ["FAKE_FZF_LOG"], "a").write("\\n".join(lines) + "\\n")
pick = int(os.environ.get("FAKE_FZF_PICK", "1"))
if pick == 0 or pick > len(lines):
    sys.exit(130)
out = []
if "--print-query" in sys.argv:
    out.append(os.environ.get("FAKE_FZF_QUERY", ""))
if "--expect" in sys.argv:
    out.append(os.environ.get("FAKE_FZF_KEY", ""))
out.append(lines[pick - 1])
print("\\n".join(out))
"""
(BIN / "fzf").write_text(FAKE_FZF)
(BIN / "fzf").chmod(0o755)

os.environ.update(
    CLAUDE_CONFIG_DIR=str(CLAUDE_DIR),
    CORRAL_STATE=str(STATE_DIR),
    CORRAL_CONFIG=str(CONFIG_DIR),
    TMUX_TMPDIR=str(TMUX_DIR),
    CORRAL_NO_ADOPT="1",
    CORRAL_GH_POLL="0",
    CORRAL_TICK="0.25",  # the sidebar looks 4x a second: waits for the screen end sooner
    PATH=f"{BIN}{os.pathsep}{os.environ.get('PATH', '')}",
    SHELL="/bin/sh",  # new sessions start through $SHELL -lc; keep the developer's shell config out
)
for key in ("TMUX", "TMUX_PANE", "CC_SIDEBAR_STATE", "CC_SIDEBAR_SESSION"):
    os.environ.pop(key, None)


@pytest.fixture
def terminal_notifier():
    """terminal-notifier is installed (a fake that records its calls, like the others)."""
    fake = BIN / "terminal-notifier"
    fake.write_text((BIN / "osascript").read_text().replace("'osascript'", "'terminal-notifier'"))
    fake.chmod(0o755)
    yield fake
    fake.unlink(missing_ok=True)


@pytest.fixture
def many(project):
    """Make n light sessions in corral: a `sleep` in a pane, with the session file and a
    transcript like Claude's. Cheap, so tests can have 50."""
    started = []

    def make(n: int) -> None:
        for i in range(n):
            folder = project(f"p{i}")
            pane = tmux("new-window", "-d", "-t", "corral:", "-P", "-F", "#{pane_id}", "sleep 3600")
            pid = int(tmux("display-message", "-p", "-t", pane, "#{pane_pid}"))
            sid = str(uuid.uuid4())
            now = int(time.time() * 1000)
            (paths.SESSIONS_DIR / f"{pid}.json").write_text(json.dumps({
                "pid": pid, "sessionId": sid, "cwd": str(folder), "name": f"session {i}", "status": "idle",
                "startedAt": now, "statusUpdatedAt": now, "kind": "interactive",
            }))  # fmt: skip
            transcript = paths.PROJECTS_DIR / str(folder).replace("/", "-") / f"{sid}.jsonl"
            transcript.parent.mkdir(parents=True, exist_ok=True)
            lines = [{"type": "ai-title", "aiTitle": f"task {i}"}] + [
                {"type": "assistant", "timestamp": "2026-12-29T10:00:00Z", "message": {"content": "x" * 200}}
                for _ in range(200)
            ]
            transcript.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
            started.append(pid)

    yield make
    for pid in started:
        (paths.SESSIONS_DIR / f"{pid}.json").unlink(missing_ok=True)


@pytest.fixture
def claude_without_plugin(tmp_path):
    """`claude` on PATH answers `claude plugin list` with no corral plugin (still never runs a
    real session). For the sidebar too: it's the same PATH. Restored afterwards."""
    stub = BIN / "claude"
    before = stub.read_text()
    state = tmp_path / "claude-state.json"
    state.write_text(json.dumps({"plugins": [], "marketplaces": []}))
    stub.write_text(FAKE_CLAUDE.format(python=sys.executable, state=str(state)))
    yield
    stub.write_text(before)


@pytest.fixture
def config_file():
    """Where your config.toml goes in the test world; removed afterwards."""
    path = CONFIG_DIR / "config.toml"
    yield path
    path.unlink(missing_ok=True)


@pytest.fixture
def keys_file():
    """Where your keys.toml goes in the test world; removed afterwards."""
    path = CONFIG_DIR / "keys.toml"
    yield path
    path.unlink(missing_ok=True)


def pytest_collection_modifyitems(config, items):
    if os.environ.get("PYTEST_XDIST_WORKER"):  # beside other tests, a timing test measures them
        alone = pytest.mark.skip(reason="timing: run alone (uv run pytest -m timing), not beside other tests")
        for item in items:
            if "timing" in item.keywords:
                item.add_marker(alone)
    if shutil.which("tmux"):
        return
    skip = pytest.mark.skip(reason="needs tmux")
    for item in items:
        if "integration" in item.keywords or "e2e" in item.keywords:
            item.add_marker(skip)


from corral import core, paths  # noqa: E402  (after the environment above is set)


def tmux(*args: str) -> str:
    return subprocess.run(["tmux", *args], capture_output=True, text=True).stdout.strip()


# Starting a process (a fake agent, a sidebar) is not what these tests measure, and on a busy
# machine Python can take several seconds to start. Waits for a process to come up get this
# much longer limit; it costs passing tests nothing, since a wait returns as soon as it's met.
STARTUP_TIMEOUT = 30.0


def wait_for(predicate, timeout: float = 8.0, what: str = "condition"):
    start = time.time()
    end = start + timeout
    while time.time() < end:
        value = predicate()
        if value:
            return value
        time.sleep(0.1)
    raise AssertionError(f"timed out after {time.time() - start:.0f}s waiting for {what}")


def _wipe(folder: Path) -> None:
    """Empty a folder. An agent that's still exiting may remove its own files meanwhile."""
    for child in folder.iterdir():
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
        else:
            child.unlink(missing_ok=True)


@pytest.fixture(autouse=True)
def no_tmux_escapes():
    """Fail any test during which something tried to reach a tmux server outside the test world."""
    before = ESCAPES.read_text() if ESCAPES.exists() else ""
    yield
    after = ESCAPES.read_text() if ESCAPES.exists() else ""
    assert after == before, f"tried to reach a tmux server outside the test world:\n{after[len(before) :]}"


@pytest.fixture(autouse=True)
def clean_world(request):
    """Integration and e2e tests start with no tmux server, no sessions and no corral state."""
    if not (request.node.get_closest_marker("integration") or request.node.get_closest_marker("e2e")):
        yield
        return
    kill_tmux_server()
    for d in (paths.SESSIONS_DIR, paths.PROJECTS_DIR, paths.STATE_DIR):
        d.mkdir(parents=True, exist_ok=True)
        _wipe(d)
    yield
    kill_tmux_server()


def kill_tmux_server() -> None:
    """Stop the test tmux server and wait until its process is gone: kill-server returns while
    it is still exiting, and a test starting a server in that moment would talk to the old one."""
    pid = tmux("display-message", "-p", "#{pid}")  # empty when no server is running
    tmux("kill-server")
    end = time.time() + 5
    while pid.isdigit() and time.time() < end:
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            return
        time.sleep(0.02)


@pytest.fixture
def corral():
    """corral's tmux layout: session `corral`, window `main`, a sidebar pane on the left.
    The sidebar is a stand-in process, so core's operations are tested on their own."""
    # -f /dev/null: the test server ignores the developer's ~/.tmux.conf (base-index etc.)
    tmux("-f", "/dev/null", "new-session", "-d", "-s", paths.TMUX_SESSION, "-n", "main", "-x", "200", "-y", "50",
         "sleep 3600")  # fmt: skip
    tmux("set", "-w", "-t", f"{paths.TMUX_SESSION}:main", "@cc_main", "1")
    tmux("set", "-p", "-t", f"{paths.TMUX_SESSION}:main.{{top-left}}", "@cc_role", "sidebar")
    return paths.TMUX_SESSION


@dataclass
class Agent:
    pane: str
    pid: int

    @property
    def session_id(self) -> str:
        return next(
            s.session_id for s in core.snapshot().sessions + core.snapshot().outside if s.pid == self.pid
        )


class Agents:
    def __init__(self) -> None:
        self.known: set[str] = set()

    def start(
        self,
        name: str,
        cwd: Path,
        session: str | None = None,
        shell_after: bool = False,
        work: float = 0.5,
        exit_delay: float = 0.0,
        hooks: bool = True,
    ) -> Agent:
        """Start a fake agent in its own window. `shell_after`: like `claude` typed into a
        shell, the pane falls back to a shell when the agent exits."""
        target = f"{session or paths.TMUX_SESSION}:"
        cmd = [
            sys.executable,
            "-m",
            "corral.fakeagent",
            "-n",
            name,
            "--work",
            str(work),
            "--exit-delay",
            str(exit_delay),
            *([] if hooks else ["--no-hooks"]),
        ]
        if shell_after:
            cmd = ["sh", "-c", shlex.join(cmd) + "; exec sh"]
        pane = tmux("new-window", "-d", "-t", target, "-c", str(cwd), "-P", "-F", "#{pane_id}", *cmd)
        shell_pid = int(tmux("display-message", "-p", "-t", pane, "#{pane_pid}"))
        if shell_after:
            files = wait_for(lambda: list(paths.SESSIONS_DIR.glob("*.json")) and [
                f for f in paths.SESSIONS_DIR.glob("*.json") if f.stem not in self.known
            ], timeout=STARTUP_TIMEOUT, what=f"agent {name!r} to register")  # fmt: skip
            pid = int(files[0].stem)
        else:
            pid = shell_pid
            wait_for(
                lambda: (paths.SESSIONS_DIR / f"{pid}.json").exists(),
                timeout=STARTUP_TIMEOUT,
                what=f"agent {name!r} to register",
            )
        self.known.add(str(pid))
        return Agent(pane, pid)

    def type(self, agent: Agent, text: str) -> None:
        """Type a line into the agent's prompt, like a person would."""
        tmux("send-keys", "-t", agent.pane, "-l", text)
        tmux("send-keys", "-t", agent.pane, "Enter")

    def stop(self, agent: Agent) -> None:
        """The agent exits (like typing /exit)."""
        os.kill(agent.pid, signal.SIGTERM)
        wait_for(lambda: not (paths.SESSIONS_DIR / f"{agent.pid}.json").exists(), what="the agent to exit")


@pytest.fixture
def agents():
    return Agents()


@pytest.fixture(name="tmux")
def tmux_fixture():
    """Run a tmux command on the test server; returns its output."""
    return tmux


@pytest.fixture(name="wait_for")
def wait_for_fixture():
    """Poll until a condition holds (or fail after a timeout)."""
    return wait_for


@pytest.fixture
def project(tmp_path):
    """A project folder (resolved, since agents report their real path)."""

    def make(name: str) -> Path:
        d = tmp_path.resolve() / name
        d.mkdir(exist_ok=True)
        return d

    return make


@pytest.fixture
def fake_agent_cmd(monkeypatch):
    """New sessions and resumes start the fake agent instead of Claude."""
    monkeypatch.setenv("CORRAL_AGENT_CMD", f"{sys.executable} -m corral.fakeagent")


def command(name: str, *args: str, env: dict | None = None, input: str | None = None):
    """Run one of corral's installed commands (corral, corral-ctl) as a process."""
    exe = str(Path(sys.executable).with_name(name))
    return subprocess.run([exe, *args], capture_output=True, text=True, env=env, input=input, timeout=60)


@pytest.fixture(name="command")
def command_fixture():
    return command


FAKE_CLAUDE = r'''#!{python}
"""A fake `claude` CLI: just enough `claude plugin …` for corral, with state in a JSON file."""
import json, sys
STATE = {state!r}
s = json.load(open(STATE))
args = sys.argv[1:]
def save(): json.dump(s, open(STATE, "w"))
if args[:2] == ["plugin", "list"]:
    print("Installed plugins:\n")
    for p in s["plugins"]: print(f"  ❯ {{p}}\n    Status: ✔ enabled\n")
elif args[:3] == ["plugin", "marketplace", "list"]:
    for m in s["marketplaces"]: print(f"  ❯ {{m}}")
elif args[:3] == ["plugin", "marketplace", "add"]:
    s["marketplaces"].append(args[3].split("/")[-1]); save()
elif args[:3] == ["plugin", "marketplace", "remove"]:
    s["marketplaces"].remove(args[3]); save()
elif args[:2] == ["plugin", "install"]:
    if args[2].split("@")[1] not in s["marketplaces"]: sys.exit("marketplace not found")
    s["plugins"].append(args[2]); save()
elif args[:2] == ["plugin", "uninstall"]:
    s["plugins"].remove(args[2]); save()
elif args == ["--version"]:
    print("9.9.9 (Claude Code)")
'''


class FakeClaude:
    def __init__(self, folder: Path, plugins=(), marketplaces=()):
        self.state = folder / "claude-state.json"
        self.state.write_text(json.dumps({"plugins": list(plugins), "marketplaces": list(marketplaces)}))
        self.bin = folder / "bin"
        self.bin.mkdir()
        script = self.bin / "claude"
        script.write_text(FAKE_CLAUDE.format(python=sys.executable, state=str(self.state)))
        script.chmod(0o755)

    @property
    def plugins(self) -> list[str]:
        return json.loads(self.state.read_text())["plugins"]

    def env(self) -> dict:
        return {**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"}


@pytest.fixture
def fake_claude(tmp_path):
    return lambda **kw: FakeClaude(tmp_path, **kw)


def pytest_sessionfinish(session, exitstatus):
    os.system("tmux kill-server >/dev/null 2>&1")
    shutil.rmtree(WORLD, ignore_errors=True)


class CorralApp:
    """corral running for real (launcher + Textual sidebar) on the test tmux server."""

    def __init__(self, env: dict | None = None, ready: str = "Claude today") -> None:
        """`ready`: text that shows the sidebar is up (a dialog can cover the header)."""
        result = command("corral", "--no-attach", env=env)
        assert result.returncode == 0, result.stderr
        self.sidebar = wait_for(
            lambda: core.snapshot().sidebar, timeout=STARTUP_TIMEOUT, what="the sidebar pane"
        ).id
        try:
            wait_for(lambda: ready in self.screen(), timeout=STARTUP_TIMEOUT, what="the sidebar to draw")
        except AssertionError:
            raise AssertionError("the sidebar didn't draw; its pane shows:\n" + self.screen()) from None

    def screen(self) -> str:
        return tmux("capture-pane", "-p", "-t", self.sidebar)

    def press(self, *keys: str) -> None:
        """Press keys in the sidebar (tmux key names: j, Space, Enter, J, Escape…)."""
        for key in keys:
            tmux("send-keys", "-t", self.sidebar, key)
            time.sleep(0.15)  # the sidebar handles one key per event-loop turn


@pytest.fixture
def corral_app():
    return CorralApp


@pytest.fixture
def popup(tmp_path):
    """Run a corral-ctl popup in its own tmux window, as tmux would. The fake fzf picks line
    `pick` and records the offered list; returns that list once the popup has finished."""

    def run(name: str, *, pick: int = 1, env: dict | None = None) -> list[str]:
        log = tmp_path / f"fzf-{name}.log"
        exe = str(Path(sys.executable).with_name("corral-ctl"))
        env = {"FAKE_FZF_LOG": str(log), "FAKE_FZF_PICK": str(pick), **(env or {})}
        extra = " ".join(f"{k}={shlex.quote(v)}" for k, v in env.items())
        done = tmp_path / f"{name}.done"
        cmd = f"{extra} {shlex.quote(exe)} {name}; touch {shlex.quote(str(done))}"
        tmux("new-window", "-d", "-t", f"{paths.TMUX_SESSION}:", "sh", "-c", cmd)
        wait_for(done.exists, what=f"the {name} to finish")
        return log.read_text().splitlines() if log.exists() else []

    return run


FAKE_GH = """#!/bin/sh
case "$1 $2" in
  "auth status") exit 0 ;;
  "api notifications"*) cat {data} ;;
  "pr view") f="$(dirname {data})/pr-$3.json"; [ -f "$f" ] && cat "$f" || {{ echo "no pull requests found" >&2; exit 1; }} ;;
  "pr diff") f="$(dirname {data})/pr-$3.diff"; [ -f "$f" ] && cat "$f" || exit 1 ;;
  "search prs") cat "$(dirname {data})/mine.json" ;;
  "pr list") h=""; prev=""; for a in "$@"; do [ "$prev" = "--head" ] && h="$a"; prev="$a"; done
             f="$(dirname {data})/head-$h.json"; [ -f "$f" ] && cat "$f" || echo "[]" ;;
  "api -X") d="$(dirname {data})"; cat > "$d/posted.json"; echo "$@" > "$d/posted-args"
            [ -f "$d/post-fails" ] && {{ cat "$d/post-fails" >&2; exit 1; }}; echo '{{"id": 1}}' ;;
  *) exit 1 ;;
esac
"""


@pytest.fixture
def fake_gh(tmp_path):
    """A fake `gh`: logged in, and `gh api notifications` returns the given notifications.
    Returns the environment to start corral with (fake gh first on PATH, GitHub checks on)."""

    def make(
        notifications: list[dict],
        prs: dict | None = None,
        mine: list | None = None,
        heads: dict | None = None,
    ) -> dict:
        """`prs`: number → what `gh pr view <number> --json …` answers. `mine`: what
        `gh search prs --author=@me` answers."""
        bin_dir = tmp_path / "gh-bin"
        bin_dir.mkdir(exist_ok=True)
        data = tmp_path / "notifications.json"
        data.write_text(json.dumps(notifications))
        (tmp_path / "mine.json").write_text(json.dumps(mine or []))
        for branch, found in (heads or {}).items():  # `gh pr list --head <branch>` answers
            (tmp_path / f"head-{branch}.json").write_text(json.dumps(found))
        for number, answer in (prs or {}).items():
            (tmp_path / f"pr-{number}.json").write_text(json.dumps(answer))
            (tmp_path / f"pr-{number}.diff").write_text(answer.get("_diff", ""))
        script = bin_dir / "gh"
        script.write_text(FAKE_GH.format(data=shlex.quote(str(data))))
        script.chmod(0o755)
        return {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "CORRAL_GH_POLL": "900"}

    return make


@pytest.fixture
def notifications():
    """The desktop notifications sent during this test: a list of argument lists."""
    start = NOTIFICATIONS.read_text().count("\n") if NOTIFICATIONS.exists() else 0

    def sent() -> list[list[str]]:
        if not NOTIFICATIONS.exists():
            return []
        return [json.loads(line) for line in NOTIFICATIONS.read_text().splitlines()[start:]]

    return sent
