"""core against a real tmux server: discovery, the stage, moving between sessions."""

import sys
import time

import pytest

from corral import core, paths, sessions, store

pytestmark = pytest.mark.integration


def test_an_agent_running_in_corral_is_listed_with_its_name_and_folder(corral, agents, project):
    folder = project("billing-api")
    agents.start("api rate limiter", cwd=folder)
    assert [(s.display_name, s.cwd) for s in core.snapshot().sessions] == [("api rate limiter", str(folder))]


def test_opening_a_session_puts_it_on_the_stage(corral, agents, project):
    a = agents.start("first", cwd=project("a"))
    b = agents.start("second", cwd=project("b"))
    core.goto(core.snapshot(), b.pane)
    assert core.snapshot().stage.id == b.pane
    core.goto(core.snapshot(), a.pane)
    assert core.snapshot().stage.id == a.pane


def test_back_returns_to_the_previous_session(corral, agents, project):
    a = agents.start("first", cwd=project("a"))
    b = agents.start("second", cwd=project("b"))
    core.goto(core.snapshot(), a.pane)
    core.goto(core.snapshot(), b.pane)
    core.back(core.snapshot())
    assert core.snapshot().stage.id == a.pane


def test_next_and_previous_session_wrap_around(corral, agents, project):
    a = agents.start("first", cwd=project("a"))
    agents.start("second", cwd=project("b"))
    c = agents.start("third", cwd=project("c"))
    core.goto(core.snapshot(), c.pane)
    core.cycle(core.snapshot(), 1)
    assert core.snapshot().stage.id == a.pane
    core.cycle(core.snapshot(), -1)
    assert core.snapshot().stage.id == c.pane


def names(world):
    return [s.display_name for s in world.sessions]


def test_moving_a_session_changes_the_order_and_the_order_sticks(corral, agents, project):
    agents.start("first", cwd=project("a"))
    second = agents.start("second", cwd=project("b"))
    agents.start("third", cwd=project("c"))
    w = core.snapshot()
    core.move_session(w, second.session_id, -1)
    assert names(core.snapshot()) == ["second", "first", "third"]


def test_open_session_n_follows_the_arranged_order(corral, agents, project):
    agents.start("first", cwd=project("a"))
    second = agents.start("second", cwd=project("b"))
    core.move_session(core.snapshot(), second.session_id, -1)
    core.goto_index(core.snapshot(), 1)
    assert core.snapshot().stage.id == second.pane


def test_agents_left_in_a_detached_tmux_session_are_adopted(corral, agents, project, monkeypatch, tmux):
    monkeypatch.delenv("CORRAL_NO_ADOPT")
    tmux("new-session", "-d", "-s", "forgotten", "sleep 3600")
    agents.start("left behind", cwd=project("a"), session="forgotten")
    with store.update() as ui:
        ui["adopt"] = True  # you said yes once
    assert names(core.snapshot()) == []
    assert core.adopt(core.snapshot()) == 1
    assert names(core.snapshot()) == ["left behind"]


def leave_one_behind(agents, project, tmux):
    tmux("new-session", "-d", "-s", "forgotten", "sleep 3600")
    return agents.start("left behind", cwd=project("a"), session="forgotten")


@pytest.mark.parametrize("answer", [None, False])
def test_until_you_say_yes_nothing_is_moved_in(corral, agents, project, monkeypatch, tmux, answer):
    monkeypatch.delenv("CORRAL_NO_ADOPT")
    leave_one_behind(agents, project, tmux)
    with store.update() as ui:
        ui["adopt"] = answer  # None: not asked yet; False: you said no
    assert core.adopt(core.snapshot()) == 0
    assert [s.display_name for s in core.adoptable(core.snapshot())] == ["left behind"]
    assert core.adopt(core.snapshot(), force=True) == 1  # corral-ctl adopt: you asked for it
    assert names(core.snapshot()) == ["left behind"]


def test_corral_asks_once_listing_what_it_would_move_in(corral, agents, project, monkeypatch, tmux):
    monkeypatch.delenv("CORRAL_NO_ADOPT")
    leave_one_behind(agents, project, tmux)
    with store.update() as ui:
        ui["adopt"] = None
    asked = []
    core.offer_adoption(lambda question: asked.append(question) or "y")
    assert "left behind" in asked[0] and "forgotten" in asked[0]
    assert store.load()["adopt"] is True
    assert names(core.snapshot()) == ["left behind"]  # moved in right away
    core.offer_adoption(lambda question: asked.append(question) or "n")
    assert len(asked) == 1  # never asked again


def test_saying_no_leaves_them_and_is_remembered(corral, agents, project, monkeypatch, tmux):
    monkeypatch.delenv("CORRAL_NO_ADOPT")
    leave_one_behind(agents, project, tmux)
    with store.update() as ui:
        ui["adopt"] = None
    core.offer_adoption(lambda question: "n")
    assert store.load()["adopt"] is False and names(core.snapshot()) == []


def test_people_who_used_corral_before_this_keep_automatic_adoption():
    paths.UI_FILE.write_text('{"order": []}')  # a state file from before the question existed
    assert store.load()["adopt"] is True
    paths.UI_FILE.unlink()
    assert store.load()["adopt"] is None  # a new user: corral will ask


def test_a_new_session_runs_the_agent_in_its_folder_and_goes_on_stage(
    corral, project, fake_agent_cmd, wait_for
):
    folder = project("blog")
    pane = core.new_session(str(folder), name="blog draft")
    wait_for(lambda: names(core.snapshot()) == ["blog draft"], what="the new session to register")
    w = core.snapshot()
    assert (w.sessions[0].cwd, w.stage.id) == (str(folder), pane)


def test_resuming_a_closed_session_brings_it_back_with_the_same_id(corral, project, fake_agent_cmd, wait_for):
    core.resume("1111-closed", str(project("api")))
    wait_for(lambda: core.snapshot().sessions, what="the resumed session")
    assert [s.session_id for s in core.snapshot().sessions] == ["1111-closed"]


def test_resuming_a_running_session_shows_it_instead_of_starting_a_copy(
    corral, agents, project, fake_agent_cmd
):
    running = agents.start("busy one", cwd=project("api"))
    other = agents.start("other", cwd=project("web"))
    core.goto(core.snapshot(), other.pane)
    core.resume(running.session_id, str(project("api")))
    w = core.snapshot()
    assert (len(w.sessions), w.stage.id) == (2, running.pane)


def test_an_empty_stage_gets_the_most_recently_active_session(corral, agents, project):
    agents.start("older", cwd=project("a"))
    newer = agents.start("newer", cwd=project("b"))
    core.refill(core.snapshot())
    assert core.snapshot().stage.id == newer.pane


def test_with_no_sessions_the_stage_shows_the_placeholder(corral):
    core.refill(core.snapshot())
    assert core.snapshot().stage.role == "placeholder"


def test_when_an_agent_exits_its_leftover_shell_pane_closes(corral, agents, project, tmux):
    agent = agents.start("done soon", cwd=project("a"), shell_after=True)
    seen = {agent.pane}  # corral remembers which panes ever ran an agent
    agents.stop(agent)
    core.cleanup(core.snapshot(), seen)
    assert agent.pane not in tmux("list-panes", "-a", "-F", "#{pane_id}").split()


def test_a_shell_that_never_ran_an_agent_is_left_alone(corral, tmux):
    shell = tmux("new-window", "-d", "-t", "corral:", "-P", "-F", "#{pane_id}", "sh")
    core.cleanup(core.snapshot(), set())
    assert shell in tmux("list-panes", "-a", "-F", "#{pane_id}").split()


def test_restore_brings_back_every_session_in_order_with_the_first_on_stage(
    corral, project, fake_agent_cmd, wait_for
):
    last_time = [{"id": "s-api", "cwd": str(project("api"))}, {"id": "s-web", "cwd": str(project("web"))},
                 {"id": "s-docs", "cwd": str(project("docs"))}]  # fmt: skip
    assert core.restore(last_time) == 3
    wait_for(lambda: len(core.snapshot().sessions) == 3, what="three restored sessions")
    w = core.snapshot()
    assert [s.session_id for s in w.sessions] == ["s-api", "s-web", "s-docs"]
    assert w.stage.id == w.sessions[0].pane_id


def state_of(agent):
    return next(s.state for s in core.snapshot().sessions if s.pid == agent.pid)


def test_an_agent_given_a_task_shows_as_working(corral, agents, project, wait_for):
    agent = agents.start("worker", cwd=project("a"))
    assert state_of(agent) == "idle"
    agents.type(agent, "add a rate limiter")
    wait_for(lambda: state_of(agent) == "working", what="the agent to start working")


def test_an_agent_asking_permission_needs_you_and_next_waiting_jumps_to_it(corral, agents, project, wait_for):
    calm = agents.start("calm", cwd=project("a"))
    asking = agents.start("asking", cwd=project("b"))
    core.goto(core.snapshot(), calm.pane)
    agents.type(asking, "/ask Bash: rm -rf build")
    wait_for(lambda: state_of(asking) == "permission", what="the permission request")
    core.next_waiting(core.snapshot())
    assert core.snapshot().stage.id == asking.pane


def test_a_finished_task_you_have_not_seen_waits_for_you(corral, agents, project, wait_for):
    agent = agents.start("worker", cwd=project("a"))
    with store.update() as ui:  # what the sidebar records when a session first shows up
        ui["seen"][agent.session_id] = time.time()
    agents.type(agent, "write the tests")
    wait_for(lambda: state_of(agent) == "working", what="work to start")
    wait_for(lambda: state_of(agent) == "waiting", what="the finished task to wait for you")


def test_renaming_a_session_renames_the_agent_once_its_prompt_is_empty(corral, agents, project, wait_for):
    agent = agents.start("untitled", cwd=project("a"))
    core.request_rename(agent.pane, "billing fix")
    assert names(core.snapshot()) == ["billing fix"]  # shown at once, as pending

    def applied():
        core.apply_renames(core.snapshot())
        return not core.snapshot().ui["renames"] and names(core.snapshot()) == ["billing fix"]

    wait_for(applied, what="the rename to reach the agent")


def test_a_rename_never_types_over_a_draft(corral, agents, project, tmux):
    agent = agents.start("untitled", cwd=project("a"))
    tmux("send-keys", "-t", agent.pane, "-l", "half-written prompt")  # typed, not sent
    core.request_rename(agent.pane, "billing fix")
    for _ in range(5):
        core.apply_renames(core.snapshot())
        time.sleep(0.1)
    assert "half-written prompt" in tmux("capture-pane", "-p", "-t", agent.pane)
    assert "/rename" not in tmux("capture-pane", "-p", "-t", agent.pane)
    assert core.snapshot().ui["renames"] == {agent.pane: "billing fix"}  # still waiting


def test_switching_sessions_keeps_full_screen(corral, agents, project):
    a = agents.start("first", cwd=project("a"))
    b = agents.start("second", cwd=project("b"))
    core.goto(core.snapshot(), a.pane)
    core.zoom(core.snapshot(), on=True)
    core.goto(core.snapshot(), b.pane)
    w = core.snapshot()
    assert (w.stage.id, core.is_zoomed(w.sidebar.window)) == (b.pane, True)


def test_answering_yes_to_a_permission_request_lets_the_agent_finish(corral, agents, project, wait_for):
    agent = agents.start("asking", cwd=project("a"))
    agents.type(agent, "/ask Bash: pytest")
    wait_for(lambda: state_of(agent) == "permission", what="the permission request")
    agents.type(agent, "y")
    wait_for(lambda: state_of(agent) == "working", what="it to carry on")
    wait_for(lambda: state_of(agent) in ("idle", "waiting"), what="it to finish")


def test_an_agent_asking_permission_says_what_and_how_to_answer(corral, agents, project, tmux, wait_for):
    agent = agents.start("asking", cwd=project("a"))
    agents.type(agent, "/ask Bash: pytest -x")
    wait_for(lambda: "Bash: pytest -x" in tmux("capture-pane", "-p", "-t", agent.pane)
             and "type y to allow" in tmux("capture-pane", "-p", "-t", agent.pane), what="the request on screen")  # fmt: skip


def test_an_agent_stopped_mid_task_writes_nothing_afterwards(corral, agents, project, wait_for):
    agent = agents.start("busy", cwd=project("a"))  # tasks take 0.5 s in tests
    agents.type(agent, "a long task")
    wait_for(lambda: state_of(agent) == "working", what="work to start")
    agents.stop(agent)
    time.sleep(1.0)  # past the moment the task would have finished
    assert not (paths.SESSIONS_DIR / f"{agent.pid}.json").exists()


def test_an_agent_redraws_its_screen_when_its_pane_is_resized(corral, agents, project, tmux, wait_for):
    agent = agents.start("resizable", cwd=project("a"))
    agents.type(agent, "/ask Bash: make deploy")
    tmux("resize-window", "-t", tmux("display-message", "-p", "-t", agent.pane, "#{window_id}"), "-x", "70")

    def redrawn():
        lines = tmux("capture-pane", "-p", "-t", agent.pane).splitlines()
        return "type y to allow" in lines[0] and lines[2] == "─" * 70

    wait_for(redrawn, what="a redraw at the new width")


def test_restore_keeps_the_saved_order_even_when_sessions_start_at_different_speeds(
    corral, project, monkeypatch, wait_for
):
    # The first session is slow to start (as a real agent can be), so it registers last.
    slow_first = (f'sh -c \'case "$*" in *s-api*) sleep 1;; esac; exec "$0" -m corral.fakeagent "$@"\' '
                  f"{sys.executable}")  # fmt: skip
    monkeypatch.setenv("CORRAL_AGENT_CMD", slow_first)
    last_time = [{"id": "s-api", "cwd": str(project("api"))}, {"id": "s-web", "cwd": str(project("web"))}]
    core.restore(last_time)
    wait_for(lambda: len(core.snapshot().sessions) == 2, what="both restored")
    assert [s.session_id for s in core.snapshot().sessions] == ["s-api", "s-web"]


def test_a_pinned_session_becomes_number_one_and_alt_1_opens_it(corral, agents, project):
    agents.start("first", cwd=project("a"))
    third = agents.start("third", cwd=project("c"))
    agents.start("second", cwd=project("b"))
    core.toggle_pin(core.snapshot(), third.session_id)
    assert names(core.snapshot())[0] == "third"
    core.goto_index(core.snapshot(), 1)
    assert core.snapshot().stage.id == third.pane


def test_pinning_again_unpins(corral, agents, project):
    agents.start("first", cwd=project("a"))
    second = agents.start("second", cwd=project("b"))
    core.toggle_pin(core.snapshot(), second.session_id)
    core.toggle_pin(core.snapshot(), second.session_id)
    assert names(core.snapshot()) == ["first", "second"]


def test_restarting_an_agent_resumes_the_same_conversation_in_its_place(
    corral, agents, project, fake_agent_cmd, wait_for
):
    agents.start("first", cwd=project("a"))
    stuck = agents.start("stuck", cwd=project("b"), exit_delay=1.0)  # takes a moment to shut down
    agents.start("third", cwd=project("c"))
    core.goto(core.snapshot(), stuck.pane)
    sid = stuck.session_id

    core.restart(core.snapshot(), stuck.pane)
    assert not core._alive(stuck.pid)  # never two copies of one conversation, even briefly

    def restarted():
        s = next((s for s in core.snapshot().sessions if s.session_id == sid), None)
        return s if s and s.pid != stuck.pid else None

    s = wait_for(restarted, what="the same session running in a new process")
    w = core.snapshot()
    assert names(w) == ["first", "stuck", "third"]  # still in its place
    assert w.stage.id == s.pane_id  # and still on stage


def test_restart_never_starts_a_second_copy_if_the_old_one_wont_exit(corral, agents, project, fake_agent_cmd):
    agents.start("first", cwd=project("a"))
    stubborn = agents.start("stubborn", cwd=project("b"), exit_delay=5.0)
    sid = stubborn.session_id
    assert core.restart(core.snapshot(), stubborn.pane, timeout=0.5) == ""
    time.sleep(1)
    running = [s.session_id for s in core.read_claude_sessions()]
    assert running.count(sid) == 1  # still just the old one, on its way out


def test_cloning_starts_a_new_agent_in_the_same_folder_with_a_numbered_name(
    corral, agents, project, fake_agent_cmd, wait_for
):
    folder = project("shop")
    original = agents.start("api fix", cwd=folder)
    core.clone(core.snapshot(), original.pane)
    wait_for(lambda: "api fix 2" in names(core.snapshot()), what="the clone")
    clone = next(s for s in core.snapshot().sessions if s.display_name == "api fix 2")
    assert clone.cwd == str(folder) and clone.session_id != original.session_id
    assert core.snapshot().stage.id == clone.pane_id
    core.clone(core.snapshot(), original.pane)
    wait_for(lambda: "api fix 3" in names(core.snapshot()), what="the next clone takes the next number")


def sidebar_width():
    return core.snapshot().sidebar.width


def test_dragging_the_sidebar_border_becomes_its_width_and_survives_terminal_resizes(
    corral, agents, project, tmux
):
    agents.start("only", cwd=project("a"))
    core.refill(core.snapshot())
    core.keep_sidebar_width(core.snapshot())  # corral notices the window's size
    tmux("resize-pane", "-t", core.snapshot().sidebar.id, "-x", "44")  # you drag the border
    core.keep_sidebar_width(core.snapshot())
    assert sidebar_width() == 44  # kept, not snapped back
    for columns in ("40", "150"):  # later a small terminal attaches, then a big one
        tmux("resize-window", "-t", "corral:main", "-x", columns)
        core.keep_sidebar_width(core.snapshot())
    assert sidebar_width() == 44  # your width, not the default nor the squeezed one


def test_widen_and_narrow_change_the_remembered_width(corral, agents, project):
    agents.start("only", cwd=project("a"))
    core.refill(core.snapshot())
    core.resize_sidebar(core.snapshot(), +4)
    assert sidebar_width() == paths.SIDEBAR_WIDTH + 4
    assert core.preferred_width() == paths.SIDEBAR_WIDTH + 4
    core.resize_sidebar(core.snapshot(), -100)
    assert sidebar_width() == core.MIN_WIDTH  # never narrower than this


def test_next_waiting_goes_through_the_queue_longest_waiting_first(corral, agents, project, wait_for):
    calm = agents.start("calm", cwd=project("a"))
    later = agents.start("later", cwd=project("b"))
    earlier = agents.start("earlier", cwd=project("c"))
    core.goto(core.snapshot(), calm.pane)
    with store.update() as ui:  # what the sidebar records when a session first shows up
        for a in (later, earlier):
            ui["seen"][a.session_id] = time.time()
    agents.type(earlier, "quick task")
    wait_for(lambda: state_of(earlier) == "waiting", what="'earlier' done")
    time.sleep(1.1)  # finish times are in seconds
    agents.type(later, "quick task")
    wait_for(lambda: state_of(later) == "waiting", what="'later' done")
    core.next_waiting(core.snapshot())
    assert core.snapshot().stage.id == earlier.pane  # waiting longest, though lower in the list
    core.next_waiting(core.snapshot())
    assert core.snapshot().stage.id == later.pane
    core.next_waiting(core.snapshot())
    assert core.snapshot().stage.id == earlier.pane  # round again
    core.next_waiting(core.snapshot(), -1)
    assert core.snapshot().stage.id == later.pane


def test_a_session_file_whose_pid_now_belongs_to_another_process_is_ignored(corral, agents, project):
    import json
    import subprocess

    agents.start("real", cwd=project("a"))
    newcomer = subprocess.Popen(["sleep", "60"])  # a process that got a dead session's pid
    try:
        an_hour_ago = int((time.time() - 3600) * 1000)
        (paths.SESSIONS_DIR / f"{newcomer.pid}.json").write_text(json.dumps({
            "pid": newcomer.pid, "sessionId": "gone", "cwd": str(project("b")), "name": "ghost",
            "status": "idle", "startedAt": an_hour_ago, "kind": "interactive",
        }))  # fmt: skip
        found = [s.name for s in sessions.read_claude_sessions()]
        assert "ghost" not in found and "real" in found
    finally:
        newcomer.kill()
        (paths.SESSIONS_DIR / f"{newcomer.pid}.json").unlink(missing_ok=True)


def test_a_pane_you_split_off_the_stage_by_hand_gets_its_own_window(corral, agents, project, tmux):
    one = agents.start("one", cwd=project("a"))
    two = agents.start("two", cwd=project("b"))
    core.goto(core.snapshot(), one.pane)
    extra = tmux("split-window", "-d", "-t", one.pane, "-P", "-F", "#{pane_id}", "sleep 3600")
    core.reconcile(core.snapshot())
    w = core.snapshot()
    main = [p.id for p in w.panes if p.window == w.sidebar.window]
    assert main == [w.sidebar.id, one.pane]  # sidebar and stage only
    assert extra in [p.id for p in w.panes]  # kept, not killed
    core.goto(core.snapshot(), two.pane)  # and switching still works
    assert core.snapshot().stage.id == two.pane


def test_with_corral_debug_pane_moves_and_skipped_sessions_are_logged(corral, agents, project, monkeypatch):
    import json
    import subprocess

    monkeypatch.setenv("CORRAL_DEBUG", "1")
    log = paths.STATE_DIR / "debug.jsonl"
    log.unlink(missing_ok=True)
    one = agents.start("one", cwd=project("a"))
    core.goto(core.snapshot(), one.pane)
    newcomer = subprocess.Popen(["sleep", "60"])
    try:
        (paths.SESSIONS_DIR / f"{newcomer.pid}.json").write_text(json.dumps({
            "pid": newcomer.pid, "sessionId": "gone", "startedAt": int((time.time() - 3600) * 1000),
        }))  # fmt: skip
        core.snapshot()
    finally:
        newcomer.kill()
        (paths.SESSIONS_DIR / f"{newcomer.pid}.json").unlink(missing_ok=True)
    entries = [json.loads(line) for line in log.read_text().splitlines()]
    moves = [e for e in entries if e["what"] == "tmux" and e["args"][0] in ("join-pane", "swap-pane")]
    assert moves and one.pane in moves[0]["args"] and moves[0]["code"] == 0
    assert any(e["what"] == "skip" and e["pid"] == newcomer.pid and e["why"] == "pid reused" for e in entries)
    assert not any(
        e["what"] == "tmux" and e["args"][0] == "list-panes" for e in entries
    )  # no once-a-second noise


def test_a_look_taken_before_a_session_left_corral_never_pulls_it_back(corral, agents, project, tmux):
    """The sidebar's look can be from before corral stop / uninstall moved an agent out; acting
    on it must not drag the agent back in (it would then be closed with corral)."""
    agent = agents.start("leaving", cwd=project("a"))
    stale = core.snapshot()  # the sidebar's look, before the move
    core.release([agent.pane])  # what stop / uninstall do
    core.refill(stale)
    core.goto(stale, agent.pane)
    kept = tmux("list-panes", "-s", "-t", "claude", "-F", "#{pane_id}").split()
    assert kept == [agent.pane]


def test_filling_the_stage_from_an_old_look_picks_a_session_still_in_corral(corral, agents, project, tmux):
    staying = agents.start("staying", cwd=project("a"))
    leaving = agents.start("leaving", cwd=project("b"))  # the most recent: refill's first choice
    stale = core.snapshot()
    core.release([leaving.pane])
    core.refill(stale)
    assert core.snapshot().stage.id == staying.pane
