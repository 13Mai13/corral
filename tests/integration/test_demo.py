"""corral --demo: a self-contained world with fake agents, run as a real command."""

import os
import re
import subprocess
import time

import pytest

pytestmark = pytest.mark.integration


class Demo:
    """A demo started with `corral --demo --no-attach`, inspected through its own tmux server."""

    def __init__(self, command, env=None):
        result = command("corral", "--demo", "--no-attach", env=env)
        assert result.returncode == 0, result.stderr
        match = re.search(r"demo world: (\S+)", result.stdout)
        assert match, result.stdout
        self.world = match.group(1)
        self.env = {**os.environ, "TMUX_TMPDIR": f"{self.world}/tmux"}

    @property
    def socket(self):
        return f"{self.world}/tmux/tmux-{os.getuid()}/default"

    def tmux(self, *args):
        # Always by socket path: with the folder gone, plain `tmux` would reach the default server.
        cmd = ["tmux", "-S", self.socket, *args]
        return subprocess.run(cmd, capture_output=True, text=True, env=self.env).stdout.strip()

    def status(self, command):
        env = {**self.env, "CLAUDE_CONFIG_DIR": f"{self.world}/claude", "CORRAL_STATE": f"{self.world}/state"}
        return command("corral-ctl", "status", env=env).stdout

    def stop(self):
        import shutil

        if os.path.exists(self.socket):
            self.tmux("kill-server")
        shutil.rmtree(self.world, ignore_errors=True)


@pytest.fixture
def demo(command):
    started = []

    def start(env=None):
        d = Demo(command, env)
        started.append(d)
        return d

    yield start
    for d in started:
        d.stop()


def test_the_demo_runs_named_sessions_in_its_own_world(demo, command, tmux):
    d = demo()
    listed = d.status(command)
    for name in ("api rate limiter", "flaky test hunt", "sidebar plugin", "blog draft"):
        assert name in listed
    assert tmux("list-sessions") == ""  # the normal (test) tmux server was never touched


def test_the_demo_works_without_claude_code_installed(demo, command):
    path = os.pathsep.join(
        d for d in os.environ["PATH"].split(os.pathsep) if not os.path.exists(os.path.join(d, "claude"))
    )
    d = demo(env={**os.environ, "PATH": path})
    assert "api rate limiter" in d.status(command)


def test_the_demo_comes_alive_with_work_and_a_permission_request(demo, command, wait_for):
    d = demo()
    wait_for(lambda: "working" in d.status(command) and "permission" in d.status(command), timeout=15,
             what="one session working and one asking permission")  # fmt: skip


def director_running(d) -> bool:
    return d.world in subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout


def test_a_stopped_demo_leaves_nothing_running_and_reaches_no_other_tmux(demo, wait_for):
    d = demo()
    wait_for(lambda: director_running(d), what="the demo's director to be running")
    time.sleep(1)  # well into its loop, as in real use
    d.stop()  # kills the demo server and deletes its folder
    # its director must exit, not fall back to another tmux server (the escape guard fails the test if it tries)
    wait_for(lambda: not director_running(d), timeout=5, what="the demo's director to exit")
