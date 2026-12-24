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

    def screen(self):
        """What the demo's sidebar shows."""
        panes = self.tmux("list-panes", "-a", "-F", "#{pane_id} #{@cc_role}").splitlines()
        sidebar = next(p.split()[0] for p in panes if p.endswith(" sidebar"))
        return self.tmux("capture-pane", "-p", "-t", sidebar)

    def popup_env(self):
        """The environment the demo's tmux session gives its popups (and everything it starts)."""
        env = dict(self.env)
        for line in self.tmux("show-environment", "-t", "corral").splitlines():
            if "=" in line and not line.startswith("-"):
                key, value = line.split("=", 1)
                env[key] = value
        return env

    def status(self, command):
        env = {**self.env, "CLAUDE_CONFIG_DIR": f"{self.world}/claude", "CORRAL_STATE": f"{self.world}/state"}
        return command("corral-ctl", "status", env=env).stdout

    def stop(self):
        Demo.stop_world(self.world)

    @staticmethod
    def stop_world(world):
        import shutil

        socket = f"{world}/tmux/tmux-{os.getuid()}/default"
        if os.path.exists(socket):  # by socket path only: never fall back to another server
            subprocess.run(["tmux", "-S", socket, "kill-server"], capture_output=True)
        shutil.rmtree(world, ignore_errors=True)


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


def test_the_demo_shows_todays_spend(demo, wait_for):
    d = demo()

    def spend():
        m = re.search(r"\$(\d+\.\d\d) / \$50", d.screen())
        return m and float(m.group(1)) > 0

    wait_for(spend, timeout=20, what="a non-zero spend in the header")


def test_the_demo_has_closed_sessions_to_recover(demo, command, tmp_path):
    d = demo()
    log = tmp_path / "offered.txt"
    env = {**d.env, "CLAUDE_CONFIG_DIR": f"{d.world}/claude", "CORRAL_STATE": f"{d.world}/state",
           "FAKE_FZF_LOG": str(log), "FAKE_FZF_PICK": "0"}  # look at the list, then Esc  # fmt: skip
    command("corral-ctl", "recover-popup", env=env)
    offered = log.read_text()
    assert "checkout retries" in offered and "release notes" in offered


def test_the_demo_shows_spend_from_the_start(demo):
    d = demo()
    m = re.search(r"\$(\d+\.\d\d) / \$50", d.screen())
    assert m and float(m.group(1)) > 0, d.screen()


def test_a_session_started_inside_the_demo_is_a_fake_agent(demo, command, wait_for):
    d = demo()
    env = {**d.popup_env(), "FAKE_FZF_PICK": "2"}  # line 1 is "other folder…", line 2 a project folder
    command("corral-ctl", "new-popup", env=env, input="my new task\n")
    wait_for(lambda: "my new task" in d.status(command), what="the new session to register")


def test_leaving_the_demo_leaves_nothing_behind(command, wait_for):
    result = command("corral", "--demo")  # no terminal here, so attaching ends at once
    world = re.search(r"demo world: (\S+)", result.stdout).group(1)
    assert not os.path.exists(world)
    wait_for(lambda: world not in subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout,
             timeout=5, what="the director to exit")  # fmt: skip


def test_a_director_whose_demo_is_gone_exits_and_creates_nothing(tmp_path):
    import sys

    gone = tmp_path / "corral-demo-gone"
    subprocess.run([sys.executable, "-m", "corral.demo", "direct", str(gone)], timeout=10)
    assert not gone.exists()


def test_the_demo_opens_on_the_session_that_is_working(demo):
    d = demo()
    assert "▶ 1 🟢 api rate limiter" in d.screen(), d.screen()


def test_the_demo_starts_on_a_brand_new_machine_from_a_terminal(tmp_path):
    """No corral state anywhere and a real terminal: the demo must not stop for first-run setup."""
    import pty
    import sys

    home = tmp_path / "home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CORRAL_STATE", "CLAUDE_CONFIG_DIR"))}
    env["HOME"] = str(home)
    _, terminal = pty.openpty()
    corral = os.path.join(os.path.dirname(sys.executable), "corral")
    result = subprocess.run([corral, "--demo", "--no-attach"], stdin=terminal, capture_output=True, text=True,
                            env=env, timeout=30)  # fmt: skip
    world = re.search(r"demo world: (\S+)", result.stdout)
    assert result.returncode == 0 and world, result.stdout + result.stderr
    Demo.stop_world(world.group(1))


def test_the_demo_opens_with_the_keyboard_in_the_sidebar(demo):
    d = demo()
    active = d.tmux("display-message", "-p", "-t", "corral:main", "#{@cc_role}")
    assert active == "sidebar"
