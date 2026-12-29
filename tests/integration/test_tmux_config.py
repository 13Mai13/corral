"""corral alongside a typical ~/.tmux.conf: other indexes, another prefix, the mouse, your
own Alt bindings. Sourced into the test server, never the real one."""

import pytest

from corral import core

USER_CONF = """
set -g prefix C-a
unbind C-b
set -g base-index 1
setw -g pane-base-index 1
set -g renumber-windows on
set -g mouse on
set -g status-position top
bind -n M-Space display-message "my own Alt+Space"
bind -n M-z resize-pane -Z
"""


@pytest.fixture
def user_conf(tmp_path, tmux):
    conf = tmp_path / "tmux.conf"
    conf.write_text(USER_CONF)
    # Start the server with it, as tmux does with your ~/.tmux.conf; the holder session keeps
    # the server up. -f only counts when this starts the server, so source it too, in case one
    # was already running (sourcing alone does nothing without a server).
    tmux("-f", str(conf), "new-session", "-d", "-s", "holder", "sleep 3600")
    tmux("source-file", str(conf))
    assert "my own Alt+Space" in tmux("list-keys", "-T", "root", "M-Space")
    yield
    for key in ("M-Space", "M-z"):
        tmux("unbind", "-n", key)
        tmux("set", "-gu", "@corral_kept_" + key.encode().hex())
    for opt in ("prefix", "base-index", "renumber-windows", "mouse", "status-position"):
        tmux("set", "-gu", opt)
    tmux("set", "-gwu", "pane-base-index")


def test_corral_works_with_other_indexes_and_settings(user_conf, command, agents, project, tmux):
    assert command("corral", "--no-attach").returncode == 0
    one = agents.start("one", cwd=project("a"))
    two = agents.start("two", cwd=project("b"))
    command("corral-ctl", "goto", "2")
    assert core.snapshot().stage.id == two.pane
    command("corral-ctl", "goto", "1")
    assert core.snapshot().stage.id == one.pane
    assert command("corral", "stop").returncode == 0
    kept = tmux("list-panes", "-s", "-t", "claude", "-F", "#{pane_id}").split()
    assert one.pane in kept and two.pane in kept


def test_your_own_alt_bindings_still_work_outside_corral(user_conf, command, tmux):
    command("corral", "--no-attach")
    space = tmux("list-keys", "-T", "root", "M-Space")
    assert "corral-ctl" in space  # inside corral: corral's
    assert "my own Alt+Space" in space  # anywhere else: yours, not a bare key press
    assert "resize-pane -Z" in tmux("list-keys", "-T", "root", "M-z")


def test_running_corral_again_doesnt_nest_its_own_binding(user_conf, command, tmux):
    command("corral", "--no-attach")
    command("corral", "--no-attach")
    space = tmux("list-keys", "-T", "root", "M-Space")
    assert space.count("corral-ctl") == 1 and "my own Alt+Space" in space


def test_uninstall_gives_you_your_bindings_back(user_conf, command, tmux):
    command("corral", "--no-attach")
    command("corral", "uninstall", "--yes", "--keep-plugin", "--keep-state")
    space = tmux("list-keys", "-T", "root", "M-Space")
    assert "my own Alt+Space" in space and "corral-ctl" not in space
    assert tmux("list-keys", "-T", "root", "M-Tab") == ""  # corral's own keys are just gone
