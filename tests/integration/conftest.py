"""Integration fixtures: a real (isolated) tmux server with corral's layout, and fake agents.

Fake agents are separate processes that register themselves the way Claude Code does
(see corral/fakeagent.py), so corral discovers them through its normal code paths."""

import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

from corral import core, paths

pytestmark = pytest.mark.integration


def tmux(*args: str) -> str:
    return subprocess.run(["tmux", *args], capture_output=True, text=True).stdout.strip()


def wait_for(predicate, timeout: float = 8.0, what: str = "condition"):
    end = time.time() + timeout
    while time.time() < end:
        value = predicate()
        if value:
            return value
        time.sleep(0.1)
    raise AssertionError(f"timed out waiting for {what}")


def _wipe(folder: Path) -> None:
    for child in folder.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()


@pytest.fixture(autouse=True)
def clean_world():
    """Each test starts with no tmux server, no sessions and no corral state."""
    tmux("kill-server")
    for d in (paths.SESSIONS_DIR, paths.PROJECTS_DIR, paths.STATE_DIR):
        d.mkdir(parents=True, exist_ok=True)
        _wipe(d)
    yield
    tmux("kill-server")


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

    def start(self, name: str, cwd: Path, session: str | None = None, shell_after: bool = False) -> Agent:
        """Start a fake agent in its own window. `shell_after`: like `claude` typed into a
        shell, the pane falls back to a shell when the agent exits."""
        target = f"{session or paths.TMUX_SESSION}:"
        cmd = [sys.executable, "-m", "corral.fakeagent", "-n", name, "--work", "0.5"]
        if shell_after:
            cmd = ["sh", "-c", shlex.join(cmd) + "; exec sh"]
        pane = tmux("new-window", "-d", "-t", target, "-c", str(cwd), "-P", "-F", "#{pane_id}", *cmd)
        shell_pid = int(tmux("display-message", "-p", "-t", pane, "#{pane_pid}"))
        if shell_after:
            files = wait_for(lambda: list(paths.SESSIONS_DIR.glob("*.json")) and [
                f for f in paths.SESSIONS_DIR.glob("*.json") if f.stem not in self.known
            ], what=f"agent {name!r} to register")  # fmt: skip
            pid = int(files[0].stem)
        else:
            pid = shell_pid
            wait_for(
                lambda: (paths.SESSIONS_DIR / f"{pid}.json").exists(), what=f"agent {name!r} to register"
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
