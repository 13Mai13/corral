"""The real sidebar, driven by keystrokes; checked on screen and in tmux."""

import json
import os
import shlex
import sys
import time
from pathlib import Path

import pytest

from corral import core, paths

pytestmark = pytest.mark.e2e


def ticks(n: int) -> None:
    """Wait for n of the sidebar's looks (CORRAL_TICK apart; the test world makes them quick)."""
    time.sleep(n * paths.TICK)


def stage(wait_for, pane, what):
    wait_for(lambda: core.snapshot().stage and core.snapshot().stage.id == pane, what=what)


def test_the_sidebar_lists_sessions_and_space_opens_the_selected_one(corral_app, agents, project, wait_for):
    app = corral_app()
    first = agents.start("first", cwd=project("a"))
    second = agents.start("second", cwd=project("b"))
    wait_for(lambda: "first" in app.screen() and "second" in app.screen(), what="both sessions listed")
    # (which one corral puts on stage first depends on timing; test_core covers that rule)
    app.press("j", "Space")
    stage(wait_for, second.pane, "Space to open the second session")
    app.press("k", "Space")
    stage(wait_for, first.pane, "Space to open the first session")


def row_order(app, *names):
    """The names as they appear top to bottom in the sidebar."""
    screen = app.screen()
    return sorted(names, key=screen.find)


def test_shift_j_moves_the_selected_session_down(corral_app, agents, project, wait_for):
    app = corral_app()
    agents.start("alpha", cwd=project("a"))
    agents.start("bravo", cwd=project("b"))
    wait_for(lambda: row_order(app, "alpha", "bravo") == ["alpha", "bravo"] and "bravo" in app.screen(),
             what="both listed in start order")  # fmt: skip
    app.press("J")  # cursor on alpha
    wait_for(lambda: row_order(app, "alpha", "bravo") == ["bravo", "alpha"], what="alpha to move below bravo")


def test_a_closed_session_comes_back_from_the_recover_list(corral_app, agents, project, popup, wait_for):
    app = corral_app()
    agent = agents.start("billing fix", cwd=project("billing-api"))
    sid = agent.session_id
    wait_for(lambda: "billing fix" in app.screen(), what="the session listed")
    app.press("x", "y")
    wait_for(lambda: not core.snapshot().sessions, what="the session to close")

    offered = popup(
        "recover-popup", pick=1, env={"CORRAL_AGENT_CMD": f"{sys.executable} -m corral.fakeagent"}
    )
    assert "billing fix" in offered[0]
    wait_for(lambda: [s.session_id for s in core.snapshot().sessions] == [sid], what="the same session back")
    wait_for(lambda: "billing fix" in app.screen(), what="it listed again under its name")


def test_after_a_reboot_corral_offers_to_reopen_everything_in_order(
    corral_app, agents, project, tmux, wait_for
):
    env = {**os.environ, "CORRAL_AGENT_CMD": f"{sys.executable} -m corral.fakeagent"}
    app = corral_app(env=env)
    ids = [agents.start(name, cwd=project(name)).session_id for name in ("api", "web", "docs")]
    wait_for(lambda: all(n in app.screen() for n in ("api", "web", "docs")), what="all three listed")
    ticks(4)  # the sidebar saves what's open on its next tick

    tmux("kill-server")  # the machine reboots: tmux and every agent are gone
    wait_for(lambda: not core.snapshot().sessions, what="the agents to be gone")

    app = corral_app(env=env, ready="open last time?")  # the offer to reopen
    app.press("y")
    wait_for(lambda: [s.session_id for s in core.snapshot().sessions] == ids, what="all three back, in order")


CRASH_ONCE = """
import corral.app as app
real_tick, crashed = app.Sidebar.tick, []
def tick(self):
    if len(crashed) == 0 and getattr(self, "_ticks", 0) >= 2:
        crashed.append(1)
        raise RuntimeError("injected failure")
    self._ticks = getattr(self, "_ticks", 0) + 1
    return real_tick(self)
app.Sidebar.tick = tick
app.main()
"""


def test_a_crashing_sidebar_logs_the_error_and_comes_back(tmux, wait_for):
    from corral import friendly

    pane = tmux("-f", "/dev/null", "new-session", "-d", "-s", "crash", "-x", "80", "-y", "30", "-P", "-F", "#{pane_id}",
                sys.executable, "-c", CRASH_ONCE)  # fmt: skip
    wait_for(lambda: friendly.CRASH_LOG.exists() and "injected failure" in friendly.CRASH_LOG.read_text(),
             what="the crash to be logged")  # fmt: skip
    wait_for(
        lambda: "Claude today" in tmux("capture-pane", "-p", "-t", pane), what="the sidebar to come back"
    )
    assert "Traceback" not in tmux("capture-pane", "-p", "-S", "-", "-t", pane)


ALWAYS_CRASH = """
import corral.app as app
def tick(self):
    raise RuntimeError("injected failure")
app.Sidebar.tick = tick
app.main()
"""


def test_a_sidebar_that_keeps_crashing_stops_with_a_short_message(tmux, wait_for):
    pane = tmux("-f", "/dev/null", "new-session", "-d", "-s", "crash", "-x", "100", "-y", "40", "-P", "-F", "#{pane_id}",
                sys.executable, "-c", ALWAYS_CRASH)  # fmt: skip
    wait_for(
        lambda: "crashed 3 times" in tmux("capture-pane", "-p", "-t", pane), timeout=20, what="it to give up"
    )
    history = tmux("capture-pane", "-p", "-S", "-", "-t", pane)  # everything printed, scrolled off or not
    assert "injected failure" in history and "Traceback" not in history


def notification(id, reason, number, title):
    return {"id": id, "reason": reason, "updated_at": "2026-12-20T10:00:00Z", "repository": {"full_name": "acme/shop"},
            "subject": {"title": title, "type": "PullRequest",
                        "url": f"https://api.github.com/repos/acme/shop/pulls/{number}"}}  # fmt: skip


def test_github_review_requests_show_as_a_badge(corral_app, fake_gh, wait_for):
    env = fake_gh([notification("1", "review_requested", 12, "Add cache"), notification("2", "comment", 9, "Fix it"),
                   notification("3", "subscribed", 4, "Noise")])  # fmt: skip
    app = corral_app(env=env)
    wait_for(lambda: "🔔 2 on GitHub" in app.screen(), timeout=15, what="the GitHub badge")


def test_a_session_asking_permission_says_so_in_the_sidebar(corral_app, agents, project, wait_for):
    app = corral_app()
    agent = agents.start("deploy", cwd=project("infra"))
    wait_for(lambda: "deploy" in app.screen(), what="the session listed")
    agents.type(agent, "/ask Bash: terraform apply")
    wait_for(lambda: second_line(app, "deploy").startswith("      asks "), what="the row to say it asks")


def test_the_sidebar_keeps_its_width_when_the_window_is_resized(corral_app, agents, project, tmux, wait_for):
    from corral import paths

    corral_app()
    agents.start("only", cwd=project("a"))
    wait_for(lambda: core.snapshot().stage, what="something on stage")
    tmux(
        "resize-window", "-t", "corral:main", "-x", "12"
    )  # a terminal that starts tiny (e.g. a web terminal)…
    ticks(4)
    tmux("resize-window", "-t", "corral:main", "-x", "120")  # …then grows to its real size
    wait_for(
        lambda: core.snapshot().sidebar.width == paths.SIDEBAR_WIDTH, what="the sidebar back at its width"
    )


def test_full_screen_stays_full_screen_while_the_sidebar_ticks(corral_app, agents, project, tmux, wait_for):
    corral_app()
    agent = agents.start("only", cwd=project("a"))
    stage(wait_for, agent.pane, "the agent on stage")
    tmux("resize-window", "-t", "corral:main", "-x", "120")
    core.zoom(core.snapshot(), on=True)
    ticks(6)  # a couple of sidebar ticks
    assert core.is_zoomed(core.snapshot().sidebar.window)


def test_full_screen_on_the_empty_stage_stays_full_screen(corral_app, tmux, wait_for):
    corral_app()
    wait_for(
        lambda: core.snapshot().stage and core.snapshot().stage.role == "placeholder", what="the placeholder"
    )
    tmux("resize-window", "-t", "corral:main", "-x", "120")
    core.zoom(core.snapshot(), on=True)
    ticks(6)  # a couple of sidebar ticks
    assert core.is_zoomed(core.snapshot().sidebar.window)


def test_a_session_name_with_brackets_is_shown_exactly_and_does_not_crash(
    corral_app, agents, project, wait_for
):
    from corral import friendly

    name = "[WIP] fix [/] login"
    app = corral_app()
    agents.start(name, cwd=project("a"))
    wait_for(lambda: "[WIP]" in app.screen(), what="the session listed")
    app.press("x")
    wait_for(lambda: f"Close “{name}”?" in app.screen(), what="the close dialog with the exact name")
    assert not friendly.CRASH_LOG.exists() or "MarkupError" not in friendly.CRASH_LOG.read_text()


def row_of(app, name):
    """The sidebar's first line for a session (icon and name)."""
    return next((line for line in app.screen().splitlines() if name in line), "")


def test_a_permission_request_looks_different_from_a_finished_task(corral_app, agents, project, wait_for):
    app = corral_app()
    asking = agents.start("asking", cwd=project("a"))
    agents.start("other", cwd=project("b"))
    agents.type(asking, "/ask Bash: rm -rf build")
    wait_for(lambda: "🔴" in row_of(app, "asking"), what="a red icon for the permission request")
    assert "🔴 asks" in app.screen() and "⚪ idle" in app.screen()  # the whole legend fits


def second_line(app, name):
    """The line under a session's name: its state, for how long, spend and folder."""
    lines = app.screen().splitlines()
    i = next((i for i, line in enumerate(lines) if name in line), None)
    return lines[i + 1] if i is not None and i + 1 < len(lines) else ""


def test_each_row_says_its_state_and_for_how_long(corral_app, agents, project, wait_for):
    import re

    app = corral_app()
    asking = agents.start("asking", cwd=project("a"))
    agents.start("resting", cwd=project("b"))
    agents.type(asking, "/ask Bash: make deploy")
    wait_for(lambda: re.search(r"asks \d+s ", second_line(app, "asking")), what="'asks <time>'")
    wait_for(lambda: re.search(r"idle \d+s ", second_line(app, "resting")), what="'idle <time>'")


def test_working_time_counts_from_the_start_of_the_task_not_the_last_message(
    corral_app, agents, project, wait_for
):
    import re

    app = corral_app()
    busy = agents.start("busy", cwd=project("a"), work=30)
    agents.type(busy, "a long task")  # it writes progress to its transcript every half second
    time.sleep(4)

    def seconds():
        m = re.search(r"working (\d+)s ", second_line(app, "busy"))
        return m and int(m.group(1))

    assert wait_for(seconds, what="'working <time>'") >= 3


def test_a_working_row_says_what_the_agent_is_doing(corral_app, agents, project, wait_for):
    app = corral_app()
    busy = agents.start("busy", cwd=project("a"), work=30)
    agents.type(busy, "pytest -x tests")  # the fake agent runs it as a Bash step, as Claude would
    wait_for(lambda: "Bash pytest -x" in second_line(app, "busy"), what="the current step on the row")


def test_a_row_shows_the_git_branch_and_uncommitted_changes(corral_app, agents, project, wait_for):
    import subprocess

    shop = project("shop")
    for args in (["init", "-q", "-b", "main"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                 "--allow-empty", "-m", "start"], ["switch", "-q", "-c", "fix-login"]):  # fmt: skip
        subprocess.run(["git", "-C", str(shop), *args], check=True, capture_output=True)
    (shop / "login.py").write_text("# work in progress\n")
    app = corral_app()
    agents.start("login fix", cwd=shop)
    wait_for(lambda: "shop:fix-login*" in second_line(app, "login fix"), what="branch and changes on the row")


@pytest.mark.timing
def test_a_slow_git_never_makes_the_sidebar_wait(corral_app, agents, project, wait_for, tmp_path):
    import os
    import shutil
    import subprocess

    slow = tmp_path / "slow-bin"
    slow.mkdir()
    calls = tmp_path / "git-calls.log"
    (slow / "git").write_text(f'#!/bin/sh\necho "$@" >> {calls}\nsleep 2\nexec {shutil.which("git")} "$@"\n')
    (slow / "git").chmod(0o755)
    repos = []
    for name in ("one", "two", "three"):
        d = project(name)
        subprocess.run(["git", "-C", str(d), "init", "-q"], check=True)
        repos.append(d)
    app = corral_app(
        env={**os.environ, "PATH": f"{slow}{os.pathsep}{os.environ['PATH']}", "CORRAL_GIT_CACHE": "1"}
    )
    for i, d in enumerate(repos):
        agents.start(f"agent {i}", cwd=d)
    wait_for(lambda: "agent 2" in app.screen(), what="all three listed")
    slowest, until = 0.0, time.time() + 4  # across git refreshes (the cache lasts 1 s here)
    while time.time() < until:
        for key, answered in (
            ("x", lambda: "Close “agent 0”?" in app.screen()),  # keys the sidebar
            ("n", lambda: "Close “" not in app.screen()),
        ):  # must answer at once…
            start = time.time()
            app.press(key)
            wait_for(answered, timeout=10, what=f"the answer to {key}")
            slowest = max(slowest, time.time() - start)
    assert slowest < 1.0, f"the sidebar took {slowest:.1f} s to answer a key"  # …never after git
    assert calls.exists() and "status" in calls.read_text()  # the sidebar did ask the slow git


def grouped_app(corral_app, agents, project, wait_for):
    app = corral_app()
    agents.start("api", cwd=project("shop"))
    agents.start("notes one", cwd=project("notes"))
    tests = agents.start("tests", cwd=project("shop"))
    wait_for(lambda: "tests" in app.screen(), what="all listed")
    app.press("G")
    wait_for(lambda: "▾ shop · 2" in app.screen() and "▾ notes · 1" in app.screen(), what="folder headers")
    return app, tests


def test_shift_g_groups_sessions_by_folder(corral_app, agents, project, wait_for):
    app, _ = grouped_app(corral_app, agents, project, wait_for)
    assert row_order(app, "▾ shop", "api", "tests", "▾ notes", "notes one") == [
        "▾ shop", "api", "tests", "▾ notes", "notes one",
    ]  # fmt: skip


def test_space_on_a_header_collapses_the_group_but_shows_who_needs_you(corral_app, agents, project, wait_for):
    app, tests = grouped_app(corral_app, agents, project, wait_for)
    agents.type(tests, "/ask Bash: make deploy")
    app.press("k", "Space")  # up from "api" to the shop header, then collapse it
    wait_for(
        lambda: "▸ shop · 2 · 1 needs you" in app.screen(),
        what="a collapsed header that counts who needs you",
    )
    assert "api" not in app.screen() and "notes one" in app.screen()


def test_tab_to_a_session_that_needs_you_opens_its_collapsed_group(corral_app, agents, project, wait_for):
    app, tests = grouped_app(corral_app, agents, project, wait_for)
    app.press("k", "Space")  # fold "shop"
    wait_for(lambda: "▸ shop · 2" in app.screen(), what="shop folded")
    agents.type(tests, "/ask Bash: make deploy")
    wait_for(lambda: "1 needs you" in app.screen(), what="the folded header to count it")
    app.press("Tab")
    wait_for(
        lambda: "▾ shop · 2" in app.screen() and "tests" in app.screen(), what="shop unfolded at 'tests'"
    )


def test_grouping_is_remembered_when_the_sidebar_restarts(corral_app, agents, project, tmux, wait_for):
    app, _ = grouped_app(corral_app, agents, project, wait_for)
    tmux("respawn-pane", "-k", "-t", app.sidebar, str(Path(sys.executable).with_name("corral-sidebar")))
    wait_for(lambda: "▾ shop · 2" in app.screen(), what="still grouped after a restart")


def test_s_pins_a_session_to_the_top(corral_app, agents, project, wait_for):
    app = corral_app()
    for name in ("alpha", "bravo", "charlie"):
        agents.start(name, cwd=project(name))
    wait_for(lambda: "charlie" in app.screen(), what="all listed")
    app.press("j", "j", "s")  # down to charlie, pin it
    wait_for(
        lambda: "📌" in row_of(app, "charlie") and " 1 " in row_of(app, "charlie"),
        what="charlie pinned as #1",
    )
    assert row_order(app, "charlie", "alpha", "bravo") == ["charlie", "alpha", "bravo"]


def test_pinned_sessions_get_their_own_group_when_grouped(corral_app, agents, project, wait_for):
    app, _ = grouped_app(corral_app, agents, project, wait_for)  # cursor on "api" (shop)
    app.press("s")
    wait_for(lambda: "📌 pinned · 1" in app.screen(), what="a pinned group")
    assert row_order(app, "📌 pinned", "▾ shop", "▾ notes")[0] == "📌 pinned"  # the pinned group comes first


def test_shift_f_filters_to_who_needs_you_and_says_so(corral_app, agents, project, wait_for):
    app = corral_app()
    agents.start("calm", cwd=project("a"))
    asking = agents.start("asking", cwd=project("b"))
    agents.start("other", cwd=project("c"))
    agents.type(asking, "/ask Bash: make deploy")
    wait_for(lambda: "🔴" in row_of(app, "asking"), what="the permission request")
    app.press("F")
    wait_for(lambda: "showing: needs you · 1 of 3" in app.screen(), what="the filter named on screen")
    assert "asking" in app.screen() and "calm" not in app.screen() and "other" not in app.screen()
    app.press("F", "F", "F")  # back round to everything
    wait_for(lambda: "calm" in app.screen() and "showing:" not in app.screen(), what="everything again")


def test_a_filter_with_no_matches_says_so(corral_app, agents, project, wait_for):
    app = corral_app()
    agents.start("calm", cwd=project("a"))
    wait_for(lambda: "calm" in app.screen(), what="listed")
    app.press("F")  # needs you: nobody does
    wait_for(lambda: "nobody needs you right now" in app.screen(), what="a message instead of a blank list")


def test_shift_s_sorts_who_needs_you_first_and_says_so(corral_app, agents, project, wait_for):
    app = corral_app()
    agents.start("calm", cwd=project("a"))
    agents.start("other", cwd=project("b"))
    asking = agents.start("asking", cwd=project("c"))
    agents.type(asking, "/ask Bash: make deploy")
    wait_for(lambda: "🔴" in row_of(app, "asking"), what="the permission request")
    app.press("S")
    wait_for(lambda: "sorted: needs you first · S" in app.screen(), what="the sort named on screen")
    assert row_order(app, "asking", "calm", "other")[0] == "asking"
    assert " 3 " in row_of(app, "asking")  # still session 3: Alt+3 still means it


def test_shift_r_restarts_an_agent_on_the_same_conversation(corral_app, agents, project, wait_for):
    import os

    app = corral_app(env={**os.environ, "CORRAL_AGENT_CMD": f"{sys.executable} -m corral.fakeagent"})
    stuck = agents.start("stuck", cwd=project("a"))
    sid = stuck.session_id
    wait_for(lambda: "stuck" in app.screen(), what="listed")
    app.press("R")
    wait_for(lambda: "Restart “stuck”?" in app.screen(), what="the restart question")
    app.press("y")

    def restarted():
        return any(s.session_id == sid and s.pid != stuck.pid for s in core.snapshot().sessions)

    wait_for(restarted, what="the same conversation in a new process")


def test_c_clones_the_selected_session(corral_app, agents, project, wait_for):
    import os

    app = corral_app(env={**os.environ, "CORRAL_AGENT_CMD": f"{sys.executable} -m corral.fakeagent"})
    agents.start("api fix", cwd=project("shop"))
    wait_for(lambda: "api fix" in app.screen(), what="listed")
    app.press("c")
    wait_for(lambda: "api fix 2" in app.screen(), what="the clone in the list")


def test_m_marks_sessions_and_x_closes_all_the_marked_ones(corral_app, agents, project, wait_for):
    app = corral_app()
    for name in ("alpha", "bravo", "charlie"):
        agents.start(name, cwd=project(name))
    wait_for(lambda: "charlie" in app.screen(), what="all listed")
    app.press("m", "j", "j", "m")  # mark alpha and charlie
    wait_for(lambda: "✓" in row_of(app, "alpha") and "✓" in row_of(app, "charlie"), what="two marks")
    assert "✓" not in row_of(app, "bravo")
    app.press("x")
    wait_for(lambda: "Close 2 sessions?" in app.screen(), what="one question for all of them")
    app.press("y")
    wait_for(lambda: [s.display_name for s in core.snapshot().sessions] == ["bravo"], what="only bravo left")


def test_escape_clears_the_marks(corral_app, agents, project, wait_for):
    app = corral_app()
    agents.start("alpha", cwd=project("a"))
    wait_for(lambda: "alpha" in app.screen(), what="listed")
    app.press("m")
    wait_for(lambda: "✓" in row_of(app, "alpha"), what="marked")
    app.press("Escape")
    wait_for(lambda: "✓" not in row_of(app, "alpha"), what="marks cleared")


def test_shift_r_restarts_all_the_marked_sessions(corral_app, agents, project, wait_for):
    import os

    app = corral_app(env={**os.environ, "CORRAL_AGENT_CMD": f"{sys.executable} -m corral.fakeagent"})
    a = agents.start("alpha", cwd=project("a"))
    b = agents.start("bravo", cwd=project("b"))
    ids = {a.session_id: a.pid, b.session_id: b.pid}
    wait_for(lambda: "bravo" in app.screen(), what="listed")
    app.press("m", "j", "m", "R")
    wait_for(lambda: "Restart 2 sessions?" in app.screen(), what="one question for both")
    app.press("y")

    def both_restarted():
        now = {s.session_id: s.pid for s in core.snapshot().sessions}
        return all(sid in now and now[sid] != pid for sid, pid in ids.items())

    wait_for(both_restarted, timeout=20, what="both on their own conversations, in new processes")


def add_note(app, text, wait_for, on: str = ""):
    app.press("t")
    wait_for(lambda: f"Note for “{on}" in app.screen(), what=f"the note prompt for {on or 'the session'}")
    type_into_prompt(app, text, wait_for)
    app.press("Enter")


def prompt_text(app) -> str | None:
    """What's typed in the open prompt's input box (drawn between ▊ and ▎), if one is open."""
    for line in app.screen().splitlines():
        if "▊" in line and "▎" in line:
            inner = line.split("▊", 1)[1].rsplit("▎", 1)[0].strip()
            if inner.strip("▔▁"):
                return inner
    return None


def type_into_prompt(app, text, wait_for):
    """Clear a prompt and type `text`, until it shows. A prompt takes a moment to get focus,
    and keys sent before that are dropped (a person never types that fast; a busy test can).
    A `~` typed last and then deleted proves the whole line arrived, even an empty one."""

    def shows(seen: str | None) -> bool:  # a long line scrolls: the box shows its end
        return bool(seen) and seen.endswith("~") and (text + "~").endswith(seen)

    def typed():
        app.press("C-u")
        tmux_type(app, text + "~")
        try:
            return wait_for(lambda: shows(prompt_text(app)), timeout=1.5, what="the text in the prompt")
        except AssertionError:
            return False

    wait_for(typed, timeout=10, what=f"{text!r} typed into the prompt")
    app.press("BSpace")


def find(app, text, wait_for):
    """Open find (/) and type `text`, until the find line shows it (the line takes a moment to
    get focus; keys sent before that are dropped)."""

    def typed():
        if not any(line.startswith("/") for line in app.screen().splitlines()):
            app.press("/")
        app.press("C-u")
        tmux_type(app, text)
        try:
            return wait_for(lambda: any(line.startswith("/") and text in line for line in app.screen().splitlines()),
                            timeout=1.5, what="the find line")  # fmt: skip
        except AssertionError:
            return False

    wait_for(typed, timeout=10, what=f"find {text!r}")


def tmux_type(app, text):
    from conftest import tmux as run_tmux

    # tmux reads a lone ";" argument as a command separator, even with -l; "\\;" is a literal ;
    run_tmux("send-keys", "-t", app.sidebar, "-l", "\\;" if text == ";" else text)


def test_t_adds_a_note_shown_under_the_row_and_kept_after_a_restart(
    corral_app, agents, project, tmux, wait_for
):
    app = corral_app()
    agents.start("alpha", cwd=project("a"))
    wait_for(lambda: "alpha" in app.screen(), what="listed")
    add_note(app, "design review #blocked", wait_for)
    wait_for(lambda: "📝 design review #blocked" in app.screen(), what="the note under the row")
    tmux("respawn-pane", "-k", "-t", app.sidebar, str(Path(sys.executable).with_name("corral-sidebar")))
    wait_for(lambda: "📝 design review #blocked" in app.screen(), what="the note after a restart")


def test_find_matches_tags_in_notes(corral_app, agents, project, wait_for):
    app = corral_app()
    for name in ("alpha", "bravo", "charlie"):
        agents.start(name, cwd=project(name))
    wait_for(lambda: "charlie" in app.screen(), what="all listed")
    ticks(2)  # settled: the keys below move the cursor, not a list still filling in
    app.press("j", "j")
    add_note(app, "needs a decision #blocked", wait_for, on="charlie")
    wait_for(lambda: "#blocked" in app.screen(), what="the note")
    app.press("k", "k")  # move the cursor away from charlie
    find(app, "#blocked", wait_for)
    app.press("Enter")
    wait_for(lambda: not any(line.startswith("/") for line in app.screen().splitlines()), what="find closed")
    app.press("x")
    wait_for(lambda: "Close “charlie”?" in app.screen(), what="find to land on charlie")


def test_an_empty_note_removes_it(corral_app, agents, project, wait_for):
    app = corral_app()
    agents.start("alpha", cwd=project("a"))
    wait_for(lambda: "alpha" in app.screen(), what="listed")
    add_note(app, "temporary", wait_for)
    wait_for(lambda: "📝 temporary" in app.screen(), what="the note")
    add_note(app, "", wait_for)
    wait_for(lambda: "📝" not in app.screen(), what="the note gone")


def test_r_renames_the_selected_session(corral_app, agents, project, wait_for):
    app = corral_app()
    agents.start("untitled", cwd=project("a"))
    wait_for(lambda: "untitled" in app.screen(), what="listed")
    app.press("r")
    wait_for(lambda: "Rename session" in app.screen(), what="the rename prompt")
    type_into_prompt(app, "billing fix", wait_for)
    app.press("Enter")
    wait_for(
        lambda: "billing fix" in app.screen() and "Rename session" not in app.screen(), what="the new name"
    )


def test_greater_and_less_than_widen_and_narrow_the_sidebar(corral_app, agents, project, tmux, wait_for):
    app = corral_app()
    agents.start("alpha", cwd=project("a"))
    wait_for(lambda: "alpha" in app.screen(), what="listed")

    def width():
        return int(tmux("display-message", "-p", "-t", app.sidebar, "#{pane_width}").strip())

    start = width()
    app.press(">", ">")
    wait_for(lambda: width() == start + 4, what="a wider sidebar")
    app.press("<")
    wait_for(lambda: width() == start + 2, what="a narrower sidebar")


def test_d_switches_to_one_line_per_session_and_back(corral_app, agents, project, wait_for):
    app = corral_app()
    agents.start("alpha", cwd=project("folder-a"))
    agents.start("bravo", cwd=project("folder-b"))
    wait_for(lambda: "folder-b" in app.screen(), what="both listed, two lines each")
    app.press("d")
    wait_for(
        lambda: "folder-a" not in app.screen() and "alpha" in app.screen(), what="compact: no second line"
    )
    lines = app.screen().splitlines()
    alpha, bravo = (next(i for i, line in enumerate(lines) if n in line) for n in ("alpha", "bravo"))
    assert bravo == alpha + 1  # one line per session
    assert "idle" in lines[alpha] or "s " in lines[alpha]  # the state still shows, briefly
    app.press("d")
    wait_for(lambda: "folder-a" in app.screen(), what="expanded again")


def test_compact_rows_are_remembered_after_a_restart(corral_app, agents, project, tmux, wait_for):
    app = corral_app()
    agents.start("alpha", cwd=project("folder-a"))
    wait_for(lambda: "folder-a" in app.screen(), what="listed")
    app.press("d")
    wait_for(lambda: "folder-a" not in app.screen(), what="compact")
    tmux("respawn-pane", "-k", "-t", app.sidebar, str(Path(sys.executable).with_name("corral-sidebar")))
    wait_for(
        lambda: "alpha" in app.screen() and "folder-a" not in app.screen(),
        what="still compact after a restart",
    )


def test_keys_from_keys_toml_replace_the_defaults(corral_app, agents, project, keys_file, wait_for):
    keys_file.write_text('[sidebar]\npin = "w"\n')
    app = corral_app()
    agents.start("alpha", cwd=project("a"))
    agents.start("bravo", cwd=project("b"))
    wait_for(lambda: "bravo" in app.screen(), what="listed")
    app.press("j", "s")  # s no longer pins
    time.sleep(0.5)
    assert "📌" not in app.screen()
    app.press("w")
    wait_for(lambda: "📌" in app.screen(), what="pinned with w")


def test_semicolon_opens_a_command_palette_that_runs_actions(corral_app, agents, project, wait_for):
    app = corral_app()
    agents.start("alpha", cwd=project("a"))
    wait_for(lambda: "alpha" in app.screen(), what="listed")
    tmux_type(app, ";")  # sent literally: to tmux a bare ; separates commands
    wait_for(lambda: "type a command" in app.screen(), what="the palette")
    tmux_type(app, "pin")
    wait_for(lambda: "Pin to the top" in app.screen(), what="typing to narrow it to the pin command")
    app.press("Enter")
    wait_for(lambda: "📌" in row_of(app, "alpha"), what="the pin action to run")


def test_a_background_agent_that_finishes_sends_a_desktop_notification(
    corral_app, agents, project, notifications, wait_for
):
    app = corral_app()
    watched = agents.start("watched", cwd=project("a"), work=3)  # long enough for a slow CI runner's
    busy = agents.start("busy", cwd=project("b"), work=3)  # sidebar to see them working
    wait_for(lambda: "busy" in app.screen(), what="listed")
    app.press("Space")  # the first row, "watched", goes on stage; "busy" stays in the background
    agents.type(busy, "a task")
    wait_for(lambda: "working" in second_line(app, "busy"), what="busy working")
    sent = wait_for(notifications, timeout=15, what="the notification")
    assert sent[0][-2:] == ["✅ busy finished", "ready for you"]
    agents.type(watched, "a task")  # the one on stage: you're watching it, no notification
    wait_for(lambda: "working" in second_line(app, "watched"), what="watched working")
    wait_for(lambda: "working" not in second_line(app, "watched"), what="watched finished")
    ticks(4)  # a tick or two later
    assert len(notifications()) == 1


def test_a_permission_request_in_the_background_sends_a_notification_saying_what_it_asks(
    corral_app, agents, project, notifications, wait_for
):
    app = corral_app()
    agents.start("watched", cwd=project("a"))
    asking = agents.start("asking", cwd=project("b"))
    wait_for(lambda: "asking" in app.screen(), what="listed")
    app.press("Space")  # "watched" on stage
    agents.type(asking, "/ask Bash")
    sent = wait_for(notifications, timeout=15, what="the notification")
    assert sent[0][-2:] == ["🔴 asking needs you", "Claude needs your permission to use Bash"]


def test_clicking_a_notification_opens_that_session(
    corral_app, agents, project, notifications, terminal_notifier, wait_for
):
    import subprocess

    app = corral_app()
    agents.start("watched", cwd=project("a"))
    busy = agents.start("busy", cwd=project("b"), work=3)  # the sidebar must see it working
    wait_for(lambda: "busy" in app.screen(), what="listed")
    app.press("Space")  # "watched" on stage
    agents.type(busy, "a task")
    sent = wait_for(notifications, timeout=15, what="the notification")
    argv = sent[0]
    assert argv[0] == "terminal-notifier"
    click = dict(zip(argv[1::2], argv[2::2], strict=True))["-execute"]
    subprocess.run(["sh", "-c", click], check=True)  # what terminal-notifier runs on a click
    assert core.snapshot().stage.id == busy.pane


def test_config_toml_turns_off_finished_notifications_but_not_permission_requests(
    corral_app, agents, project, notifications, config_file, wait_for
):
    config_file.write_text("[notifications]\nfinished = false\n")
    app = corral_app()
    agents.start("watched", cwd=project("a"))
    busy = agents.start("busy", cwd=project("b"), work=2)
    asking = agents.start("asking", cwd=project("c"))
    wait_for(lambda: "asking" in app.screen(), what="listed")
    app.press("Space")  # "watched" on stage
    agents.type(busy, "a task")
    wait_for(lambda: "working" in second_line(app, "busy"), what="busy working")
    wait_for(lambda: "working" not in second_line(app, "busy"), what="busy finished")
    agents.type(asking, "/ask Bash")
    wait_for(notifications, timeout=15, what="the permission notification")
    ticks(4)
    assert [n[-2] for n in notifications()] == ["🔴 asking needs you"]  # and nothing for "busy"


def test_do_not_disturb_holds_notifications_and_sums_them_up_after(
    corral_app, agents, project, notifications, wait_for
):
    app = corral_app()
    agents.start("watched", cwd=project("a"))
    busy = agents.start("busy", cwd=project("b"), work=2)
    wait_for(lambda: "busy" in app.screen(), what="listed")
    app.press("Space")  # "watched" on stage
    app.press("D")
    wait_for(lambda: "🔕 quiet until" in app.screen(), what="do not disturb shown")
    agents.type(busy, "a task")
    wait_for(lambda: "working" in second_line(app, "busy"), what="busy working")
    wait_for(lambda: "working" not in second_line(app, "busy"), what="busy finished")
    ticks(4)  # a tick or two
    assert notifications() == []  # held back
    app.press("D")
    sent = wait_for(notifications, what="the summary")
    assert sent[0][-2:] == ["🔕 While you were away", "✅ busy finished"]
    wait_for(lambda: "🔕" not in app.screen(), what="do not disturb off")


def test_a_working_agent_that_goes_quiet_is_flagged_and_announced_once(
    corral_app, agents, project, notifications, config_file, wait_for
):
    config_file.write_text("[agents]\nstuck_after = 0.05\n")  # 3 seconds, for the test
    app = corral_app()
    agents.start("watched", cwd=project("a"))
    api = agents.start("api", cwd=project("b"))
    wait_for(lambda: "api" in app.screen(), what="listed")
    app.press("Space")  # "watched" on stage
    agents.type(api, "/hang")
    wait_for(lambda: "🟠" in row_of(app, "api") and "quiet" in second_line(app, "api"), what="the flag")
    sent = wait_for(notifications, what="the notification")
    assert sent[0][-2:] == ["🟠 api may be stuck", "no activity for a while"]
    ticks(4)
    assert len(notifications()) == 1


def test_an_agent_that_finishes_while_the_sidebar_restarts_is_still_announced_once(
    corral_app, agents, project, notifications, tmux, wait_for
):
    app = corral_app()
    agents.start("watched", cwd=project("a"))
    busy = agents.start("busy", cwd=project("b"), work=3)  # the sidebar must see it working
    wait_for(lambda: "busy" in app.screen(), what="listed")
    app.press("Space")  # "watched" on stage
    agents.type(busy, "a task")
    wait_for(lambda: "working" in second_line(app, "busy"), what="busy working")
    sidebar = shlex.quote(str(Path(sys.executable).with_name("corral-sidebar")))
    tmux("respawn-pane", "-k", "-t", app.sidebar, f"sleep 5; exec {sidebar}")  # down while it finishes
    sent = wait_for(notifications, timeout=20, what="the notification after the restart")
    assert sent[0][-2:] == ["✅ busy finished", "ready for you"]
    tmux("respawn-pane", "-k", "-t", app.sidebar, sidebar)  # and again: nothing new to say
    wait_for(lambda: "busy" in app.screen(), what="the sidebar back")
    ticks(6)
    assert len(notifications()) == 1


def test_the_sidebar_moves_a_pane_split_into_the_main_window_by_hand_to_its_own(
    corral_app, agents, project, tmux, wait_for
):
    app = corral_app()
    one = agents.start("one", cwd=project("a"))
    wait_for(lambda: "one" in app.screen(), what="listed")
    app.press("Space")
    stage(wait_for, one.pane, "one on stage")
    extra = tmux("split-window", "-d", "-t", one.pane, "-P", "-F", "#{pane_id}", "sleep 3600")

    def main_window():
        w = core.snapshot()
        return [p.id for p in w.panes if p.window == w.sidebar.window]

    wait_for(lambda: main_window() == [app.sidebar, one.pane], what="the extra pane moved out")
    assert extra in tmux("list-panes", "-s", "-t", "corral", "-F", "#{pane_id}").split()  # not closed


def test_shift_q_stops_corral_after_asking_and_agents_keep_running(
    corral_app, agents, project, tmux, wait_for
):
    app = corral_app()
    agent = agents.start("keep me", cwd=project("a"))
    wait_for(lambda: "keep me" in app.screen(), what="listed")
    app.press("Q")
    wait_for(lambda: "Stop corral?" in app.screen(), what="the question")
    app.press("n")  # changed your mind
    wait_for(lambda: "Stop corral?" not in app.screen(), what="the question gone")
    app.press("Q", "y")
    wait_for(
        lambda: "corral" not in tmux("list-sessions", "-F", "#{session_name}").split(), what="corral closed"
    )
    assert agent.pane in tmux("list-panes", "-s", "-t", "claude", "-F", "#{pane_id}").split()


def test_with_fifty_sessions_the_sidebar_still_answers_keys_quickly(corral_app, many, wait_for):
    app = corral_app()
    many(50)
    wait_for(lambda: "session 0" in app.screen(), timeout=15, what="the list")
    ticks(4)  # a look after the last session file was written, so all 50 are listed
    find(app, "session 49", wait_for)
    start = time.time()
    app.press("Enter")
    wait_for(lambda: not any(line.startswith("/") for line in app.screen().splitlines()), what="find closed")
    app.press("x")  # x asks about the session under the cursor
    wait_for(lambda: "Close “session" in app.screen(), what="the question")
    assert "Close “session 49”?" in app.screen(), "find didn't land on the 50th"
    assert time.time() - start < 2  # the sidebar's answers, key presses included
    app.press("n")


def test_a_working_session_whose_hooks_dont_report_is_flagged_in_the_header(
    corral_app, agents, project, wait_for
):
    app = corral_app()
    blind = agents.start("blind", cwd=project("a"), work=60, hooks=False)  # no plugin in this one
    agents.start("fine", cwd=project("b"))
    wait_for(lambda: "fine" in app.screen(), what="listed")
    assert "not reporting" not in app.screen()  # idle: nothing to report yet
    agents.type(blind, "a long task")
    wait_for(lambda: "⚠ 1 not reporting status" in app.screen(), what="the warning")


def test_without_the_plugin_the_header_says_status_is_limited(corral_app, claude_without_plugin, wait_for):
    app = corral_app()
    wait_for(lambda: "⚠ no 'asks' status: no plugin" in app.screen(), what="the warning")


def test_toagent_comments_show_on_the_row_and_a_sends_them_to_that_agent(
    corral_app, agents, project, tmux, wait_for
):
    import subprocess

    shop = project("shop")
    subprocess.run(["git", "-C", str(shop), "init", "-q", "-b", "main"], check=True)
    (shop / "store.py").write_text("# TOAGENT: use a dataclass here\ndef load(path):\n    return {}\n")
    app = corral_app()
    agent = agents.start("api", cwd=shop)
    wait_for(lambda: "💬 1" in row_of(app, "api"), what="the comment counted on the row")
    assert (paths.STATE_DIR / "review-marker").read_text() == "TOAGENT:\n"  # for the commit guards
    app.press("a")
    wait_for(lambda: "Send 1 comment to “api”?" in app.screen(), what="the question, first")
    assert "store.py:1" in app.screen() and "use a dataclass here" in app.screen()  # what will be sent
    app.press("y")

    def asked():  # what the agent was given, from its transcript (its screen moves on)
        return "".join(f.read_text() for f in paths.PROJECTS_DIR.glob(f"*/{agent.session_id}.jsonl"))

    def prompts():  # each prompt the agent got, as Claude's transcript records it
        rows = [json.loads(line) for line in asked().splitlines()]
        return [
            r["message"]["content"] for r in rows if r["type"] == "user" and "content" in r.get("message", {})
        ]

    wait_for(
        lambda: any("Review comments on your changes (1)" in p for p in prompts()),
        what="the agent to get them",
    )
    (review,) = [p for p in prompts() if "Review comments" in p]  # one prompt: pasted, not typed line by line
    assert "store.py:1: use a dataclass here" in review and "never be committed" in review


def test_your_pr_failing_ci_sends_a_notification_once(corral_app, fake_gh, notifications, tmp_path, wait_for):
    mine = [{"repository": {"nameWithOwner": "me/shop"}, "number": 12, "title": "Faster checkout",
             "url": "https://github.com/me/shop/pull/12", "isDraft": False}]  # fmt: skip
    running = {"statusCheckRollup": [{"__typename": "CheckRun", "status": "IN_PROGRESS", "conclusion": ""}],
               "reviewDecision": "", "mergeable": "MERGEABLE"}  # fmt: skip
    env = {**fake_gh([], prs={"12": running}, mine=mine), "CORRAL_GH_POLL": "1"}
    corral_app(env=env)
    wait_for(lambda: (store_state := __import__("corral.store", fromlist=["load"]).load().get("my_prs"))
             and store_state.get("me/shop#12") == "running|", timeout=15, what="the first look at your PRs")  # fmt: skip
    failed = {
        **running,
        "statusCheckRollup": [{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "FAILURE"}],
    }
    (tmp_path / "pr-12.json").write_text(json.dumps(failed))
    sent = wait_for(notifications, timeout=15, what="the notification")
    assert sent[0][-2:] == ["❌ CI failed", "me/shop#12 Faster checkout"]
    ticks(12)  # more checks, nothing new
    assert len(notifications()) == 1


def test_two_agents_in_the_same_checkout_are_flagged_on_their_rows(corral_app, agents, project, wait_for):
    import subprocess

    shop = project("shop")
    (shop / "web").mkdir()
    subprocess.run(["git", "-C", str(shop), "init", "-q", "-b", "main"], check=True)
    app = corral_app()
    api = agents.start("api", cwd=shop, work=30)
    agents.start("styles", cwd=shop / "web")  # another folder, same checkout
    agents.start("notes", cwd=project("notes"))
    wait_for(lambda: "⚠ shared" in second_line(app, "styles"), what="the folder flagged")
    agents.type(api, "a long task")  # working: its second line shows what it does instead…
    wait_for(lambda: "working" in second_line(app, "api"), what="api working")
    assert "⚠" in row_of(app, "api") and "⚠" in row_of(app, "styles")  # …so the first line says it too
    assert "⚠" not in row_of(app, "notes") and "⚠" not in second_line(app, "notes")


def test_cost_shows_as_an_estimate_or_as_tokens_or_not_at_all(corral_app, config_file, tmux, wait_for):
    app = corral_app()
    wait_for(lambda: "~$0.00 / $300" in app.screen(), what="an estimate, marked ~")
    config_file.write_text('[cost]\nshow = "none"\n')
    sidebar = shlex.quote(str(Path(sys.executable).with_name("corral-sidebar")))
    tmux("respawn-pane", "-k", "-t", app.sidebar, sidebar)
    wait_for(lambda: "Claude today" in app.screen(), what="the sidebar back")
    ticks(4)
    assert "$" not in app.screen() and "░" not in app.screen()  # no amount, no bar


def test_a_sessions_branch_shows_its_pull_request_on_the_row(corral_app, agents, project, fake_gh, wait_for):
    import subprocess

    shop = project("shop")
    for args in (["init", "-q", "-b", "main"], ["remote", "add", "origin", "git@github.com:me/shop.git"],
                 ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "start"],
                 ["switch", "-q", "-c", "fix-cart"]):  # fmt: skip
        subprocess.run(["git", "-C", str(shop), *args], check=True, capture_output=True)
    heads = {"fix-cart": [{"number": 12, "title": "Fix cart", "url": "https://github.com/me/shop/pull/12",
                           "isDraft": False}]}  # fmt: skip
    prs = {"12": {"statusCheckRollup": [{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "FAILURE"}],
                  "reviewDecision": "", "mergeable": "MERGEABLE"}}  # fmt: skip
    app = corral_app(env={**fake_gh([], prs=prs, heads=heads), "CORRAL_GH_POLL": "1"})
    agents.start("api", cwd=shop)
    agents.start("notes", cwd=project("notes"))
    wait_for(lambda: "#12 ❌" in second_line(app, "api"), timeout=15, what="the PR on the row")
    assert "#" not in second_line(app, "notes")
