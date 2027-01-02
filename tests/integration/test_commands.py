"""corral's commands run as real processes against an isolated tmux server."""

import json
import os
import time

import pytest

from corral import core

pytestmark = pytest.mark.integration


def test_corral_sets_up_its_session_with_a_sidebar(command, wait_for):
    assert command("corral", "--no-attach").returncode == 0
    wait_for(lambda: core.snapshot().sidebar, what="the sidebar pane")


def test_corrals_alt_keys_only_act_inside_corral(command, tmux):
    command("corral", "--no-attach")
    binding = tmux("list-keys", "-T", "root", "M-Space")
    assert "if-shell -F" in binding and "#{==:#{session_name},corral}" in binding
    assert "send-keys M-Space" in binding  # elsewhere the key passes through


def test_goto_n_opens_session_n(command, agents, project):
    command("corral", "--no-attach")
    agents.start("first", cwd=project("a"))
    second = agents.start("second", cwd=project("b"))
    assert command("corral-ctl", "goto", "2").returncode == 0
    assert core.snapshot().stage.id == second.pane


def test_toggle_moves_focus_between_sidebar_and_stage(command, agents, project, tmux, wait_for):
    command("corral", "--no-attach")
    agent = agents.start("only", cwd=project("a"))
    command("corral-ctl", "goto", "1")
    sidebar = core.snapshot().sidebar.id

    def active():
        return tmux("display-message", "-p", "-t", "corral:main", "#{pane_id}")

    command("corral-ctl", "toggle", sidebar)
    assert active() == agent.pane
    command("corral-ctl", "toggle", agent.pane)
    assert active() == sidebar


def test_uninstall_keeps_agents_running_and_removes_corral(command, agents, project, tmux):
    command("corral", "--no-attach")
    agent = agents.start("keep me", cwd=project("a"))
    result = command("corral", "uninstall", "--yes", "--keep-plugin", "--keep-state")
    assert result.returncode == 0
    assert "uv tool uninstall corral-agents" in result.stdout  # the package's name on PyPI
    assert tmux("list-sessions", "-F", "#{session_name}").split() == ["claude"]
    assert agent.pane in tmux("list-panes", "-s", "-t", "claude", "-F", "#{pane_id}").split()
    assert tmux("list-keys", "-T", "root", "M-Space") == ""


def test_uninstall_asks_first_and_changes_nothing_on_no(command, agents, project, tmux):
    command("corral", "--no-attach")
    result = command("corral", "uninstall", input="n\n")
    assert result.returncode == 1 and "Nothing changed" in result.stdout
    assert "corral" in tmux("list-sessions", "-F", "#{session_name}").split()


def test_plugin_install_leaves_the_plugin_installed(command, fake_claude):
    claude = fake_claude()
    assert command("corral", "plugin", "install", env=claude.env()).returncode == 0
    assert claude.plugins == ["corral@corral"]


def test_plugin_install_replaces_the_old_plugin(command, fake_claude):
    claude = fake_claude(plugins=["agent-multiplexer@agent-multiplexer"], marketplaces=["agent-multiplexer"])
    command("corral", "plugin", "install", env=claude.env())
    assert claude.plugins == ["corral@corral"]


def no_tmux_env(tmp_path):
    import os
    import shutil

    bare = tmp_path / "bare-bin"
    bare.mkdir()
    for tool in ("jq", "sh"):  # everything corral needs except tmux
        if shutil.which(tool):
            (bare / tool).symlink_to(shutil.which(tool))
    return {**os.environ, "PATH": str(bare)}


def test_without_tmux_corral_says_how_to_fix_it_instead_of_crashing(command, tmp_path):
    result = command("corral", "--no-attach", env=no_tmux_env(tmp_path))
    assert result.returncode == 1
    assert "tmux: not installed" in result.stderr and "Traceback" not in result.stderr


def test_doctor_fails_and_lists_the_fix_when_tmux_is_missing(command, tmp_path):
    result = command("corral", "doctor", env=no_tmux_env(tmp_path))
    assert result.returncode == 1
    assert "✗ tmux" in result.stdout and "problem" in result.stdout


def test_without_claude_code_corral_says_how_to_install_it(command):
    import os

    path = os.pathsep.join(
        d for d in os.environ["PATH"].split(os.pathsep) if not os.path.exists(os.path.join(d, "claude"))
    )
    result = command("corral", "--no-attach", env={**os.environ, "PATH": path})
    assert result.returncode == 1 and "Claude Code" in result.stderr


def test_preview_shows_an_agents_screen_live_and_closes_on_a_key(
    command, corral, agents, project, tmux, wait_for
):
    import shlex
    import sys
    from pathlib import Path

    agent = agents.start("deployer", cwd=project("infra"), work=30)  # stays on each step long enough to see
    agents.type(agent, "/ask Bash: terraform apply")
    ctl = shlex.quote(str(Path(sys.executable).with_name("corral-ctl")))
    viewer = tmux("new-window", "-d", "-t", "corral:", "-P", "-F", "#{pane_id}", "sh", "-c",
                  f"{ctl} preview {agent.pane}; echo PREVIEW-CLOSED; sleep 30")  # fmt: skip

    def shown():
        return tmux("capture-pane", "-p", "-t", viewer)

    wait_for(lambda: "terraform apply · type y to allow" in shown(), what="the agent's screen in the preview")
    agents.type(agent, "y")  # the agent moves on…
    wait_for(lambda: "allowed; carrying on" in shown(), what="the preview to follow it live")
    tmux("send-keys", "-t", viewer, "q")
    wait_for(lambda: "PREVIEW-CLOSED" in shown(), what="the preview to close on a key")
    assert core.snapshot().stage is None or core.snapshot().stage.id != agent.pane  # the stage didn't change


def test_the_history_lists_running_and_closed_sessions_and_opens_a_running_one(
    command, corral, agents, project, popup, fake_agent_cmd, wait_for
):
    import os

    running = agents.start("live one", cwd=project("shop"))
    closed = agents.start("old one", cwd=project("blog"))
    agents.stop(closed)  # closed: only its transcript is left
    offered = popup("recover-popup", pick=1, env={"CORRAL_AGENT_CMD": os.environ["CORRAL_AGENT_CMD"]})
    rows = "\n".join(offered)
    assert "● running" in offered[0] and "live one" in offered[0]  # running ones come first
    assert "old one" in rows
    wait_for(
        lambda: core.snapshot().stage and core.snapshot().stage.id == running.pane,
        what="the running one on stage",
    )
    assert [s.display_name for s in core.snapshot().sessions].count("live one") == 1  # not started twice


def test_show_puts_that_pane_on_the_stage_and_focuses_it(command, agents, project, tmux):
    """What clicking a notification runs."""
    command("corral", "--no-attach")
    agents.start("first", cwd=project("a"))
    second = agents.start("second", cwd=project("b"))
    command("corral-ctl", "goto", "1")
    assert command("corral-ctl", "show", second.pane).returncode == 0
    assert core.snapshot().stage.id == second.pane
    assert tmux("display-message", "-p", "-t", "corral:main", "#{pane_id}") == second.pane


def test_show_ignores_a_pane_that_is_gone(command, agents, project):
    command("corral", "--no-attach")
    first = agents.start("first", cwd=project("a"))
    command("corral-ctl", "goto", "1")
    assert command("corral-ctl", "show", "%999").returncode == 0  # the session closed since
    assert core.snapshot().stage.id == first.pane


def test_dnd_silences_for_some_minutes_and_off_ends_it(command):
    import time

    from corral import store

    command("corral", "--no-attach")
    assert command("corral-ctl", "dnd", "30").returncode == 0
    assert abs(store.load()["quiet_until"] - (time.time() + 1800)) < 30
    assert command("corral-ctl", "dnd", "off").returncode == 0
    assert store.load()["quiet_until"] == 0


def test_status_short_is_a_line_for_any_tmux_status_bar(command, agents, project, wait_for):
    command("corral", "--no-attach")
    agents.start("calm", cwd=project("a"))
    asking = agents.start("asking", cwd=project("b"))
    assert command("corral-ctl", "status", "--short").stdout == "\n"  # nothing to say yet
    agents.type(asking, "/ask Bash")
    wait_for(lambda: command("corral-ctl", "status", "--short").stdout == "🔴1\n", what="one asking")


def test_running_corral_again_brings_back_a_sidebar_you_closed_by_hand(
    command, agents, project, tmux, wait_for
):
    command("corral", "--no-attach")
    agent = agents.start("one", cwd=project("a"))
    command("corral-ctl", "goto", "1")
    tmux("kill-pane", "-t", core.snapshot().sidebar.id)  # closed by hand
    assert core.snapshot().sidebar is None
    command("corral", "--no-attach")
    wait_for(lambda: core.snapshot().sidebar, what="a sidebar again")
    w = core.snapshot()
    assert w.stage and w.stage.id == agent.pane  # beside the session that was on stage


def test_running_corral_again_rebuilds_a_main_window_you_closed_by_hand(
    command, agents, project, tmux, wait_for
):
    command("corral", "--no-attach")
    agents.start("one", cwd=project("a"))
    two = agents.start("two", cwd=project("b"))
    command("corral-ctl", "goto", "1")
    tmux("kill-window", "-t", "corral:main")  # sidebar and stage gone; "two" still has its window
    command("corral", "--no-attach")
    wait_for(lambda: core.snapshot().sidebar, what="a sidebar again")
    assert core.snapshot().sidebar.in_main
    command("corral-ctl", "goto", "1")
    assert core.snapshot().stage.id == two.pane


def test_stop_closes_corral_and_leaves_every_agent_running(command, agents, project, tmux):
    command("corral", "--no-attach")
    one = agents.start("one", cwd=project("a"))
    two = agents.start("two", cwd=project("b"))
    command("corral-ctl", "goto", "1")  # one on stage, two in a hidden window
    result = command("corral", "stop")
    assert result.returncode == 0 and "tmux attach -t claude" in result.stdout
    assert tmux("list-sessions", "-F", "#{session_name}").split() == ["claude"]
    kept = tmux("list-panes", "-s", "-t", "claude", "-F", "#{pane_id}").split()
    assert one.pane in kept and two.pane in kept
    assert all(_alive(a.pid) for a in (one, two))


def test_stop_without_corral_running_says_so(command):
    result = command("corral", "stop")
    assert result.returncode == 0 and "isn't running" in result.stdout


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def test_doctor_report_has_counts_but_no_session_names_or_folders(command, agents, project):
    command("corral", "--no-attach")
    agents.start("secret-project", cwd=project("secret-folder"))
    result = command("corral", "doctor", "--report")
    assert result.returncode == 0
    assert "sessions: 1 (idle 1)" in result.stdout and "| tmux |" in result.stdout
    assert "secret" not in result.stdout
    assert os.path.expanduser("~") not in result.stdout


@pytest.mark.parametrize("attempt", range(5))
def test_a_switch_right_as_the_sidebar_fills_the_stage_is_never_undone(command, agents, project, attempt):
    """Alt+2 just as the sidebar is filling the empty stage: its look is then out of date, and
    it used to swap the placeholder back over session 2. Looks 4x a second, to hit it."""
    command("corral", "--no-attach", env={**os.environ, "CORRAL_TICK": "0.25"})
    agents.start("first", cwd=project("a"))
    second = agents.start("second", cwd=project("b"))
    command("corral-ctl", "goto", "2")
    assert core.snapshot().stage.id == second.pane, "Alt+2 didn't put session 2 on stage"
    time.sleep(0.6)  # a few looks later
    assert core.snapshot().stage.id == second.pane, "Alt+2 was undone"


SHOP_PR = {"title": "Faster checkout", "files": [
    {"path": "uv.lock", "additions": 900, "deletions": 850},
    {"path": "src/cart.py", "additions": 40, "deletions": 10},
    {"path": "tests/test_cart.py", "additions": 60, "deletions": 0},
]}  # fmt: skip


def test_pr_shows_a_prs_shape_by_kind_of_file(command, fake_gh):
    env = fake_gh([], prs={"12": SHOP_PR})
    result = command("corral-ctl", "pr", "me/shop", "12", env=env)
    assert result.returncode == 0
    assert result.stdout.startswith("me/shop#12  Faster checkout")
    assert "source         1 file     +40    -10" in result.stdout
    assert result.stdout.index("── source") < result.stdout.index("── generated")


def test_pr_says_so_when_it_cant_get_the_pr(command, fake_gh):
    result = command("corral-ctl", "pr", "me/shop", "99", env=fake_gh([]))
    assert result.returncode == 1 and "couldn't get me/shop#99" in result.stdout


def test_ctrl_o_in_the_github_list_shows_a_prs_overview(command, fake_gh):
    review = {"id": "1", "reason": "review_requested", "updated_at": "2026-12-20T10:00:00Z",
              "repository": {"full_name": "me/shop"},
              "subject": {"title": "Faster checkout", "type": "PullRequest",
                          "url": "https://api.github.com/repos/me/shop/pulls/12"}}  # fmt: skip
    env = {**fake_gh([review], prs={"12": SHOP_PR}), "FAKE_FZF_PICK": "1", "FAKE_FZF_KEY": "ctrl-o"}
    result = command("corral-ctl", "github-popup", env=env, input="\n")
    assert "me/shop#12  Faster checkout" in result.stdout and "── generated" in result.stdout


def test_pr_shows_what_people_said_and_hides_the_bots(command, fake_gh):
    talk = {**SHOP_PR,
            "comments": [{"author": {"login": "bob"}, "body": "Why a new cache?", "createdAt": "2026-12-28T09:00:00Z"},
                         {"author": {"login": "codecov"}, "body": "Coverage 91%", "createdAt": "2026-12-28T09:30:00Z"}],
            "reviews": [{"author": {"login": "alice"}, "body": "", "state": "APPROVED",
                         "submittedAt": "2026-12-28T10:00:00Z"}]}  # fmt: skip
    out = command("corral-ctl", "pr", "me/shop", "12", env=fake_gh([], prs={"12": talk})).stdout
    assert "conversation: 2 from people · 1 from bots, hidden" in out
    assert "  bob\n    Why a new cache?" in out and "  alice · approved" in out
    assert "Coverage" not in out
    assert out.index("── generated") < out.index("── conversation")  # the shape first


def test_explain_asks_the_agent_once_per_head_commit(command, fake_gh, tmp_path):
    calls = tmp_path / "agent-calls.log"
    agent = tmp_path / "agent"
    agent.write_text(f'#!/bin/sh\necho "$@" >> {calls}\n'
                     'echo "It speeds up checkout by caching carts. Read src/cart.py first."\n'
                     'echo "(read $(wc -l | tr -d " ") diff lines)"\n')  # fmt: skip
    agent.chmod(0o755)
    diff = "diff --git a/src/cart.py b/src/cart.py\n--- a/src/cart.py\n+++ b/src/cart.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n"
    env = {
        **fake_gh([], prs={"12": {**SHOP_PR, "headRefOid": "abc123", "_diff": diff}}),
        "CORRAL_AGENT_CMD": str(agent),
    }
    first = command("corral-ctl", "pr", "--explain", "me/shop", "12", env=env).stdout
    assert "── overview by the agent" in first and "Read src/cart.py first." in first
    assert "(read 6 diff lines)" in first  # it got the diff on its stdin
    assert first.index("overview by the agent") < first.index("── source")
    assert calls.read_text().count("-p") == 1 and "structural overview" in calls.read_text()
    again = command("corral-ctl", "pr", "--explain", "me/shop", "12", env=env).stdout
    assert "Read src/cart.py first." in again and calls.read_text().count("-p") == 1  # from the cache
    plain = command("corral-ctl", "pr", "me/shop", "12", env=env).stdout
    assert "Read src/cart.py first." in plain  # cached: shown without asking


def test_without_explain_the_agent_is_never_asked(command, fake_gh, tmp_path):
    env = {**fake_gh([], prs={"12": {**SHOP_PR, "headRefOid": "abc123"}}), "CORRAL_AGENT_CMD": "false"}
    out = command("corral-ctl", "pr", "me/shop", "12", env=env).stdout
    assert "overview by the agent" not in out and "Ctrl-E" in out  # says how to ask


def test_ctrl_e_in_the_github_list_asks_the_agent_for_an_overview(command, fake_gh, tmp_path):
    agent = tmp_path / "agent"
    agent.write_text('#!/bin/sh\ncat > /dev/null\necho "It caches carts."\n')
    agent.chmod(0o755)
    review = {"id": "1", "reason": "review_requested", "updated_at": "2026-12-20T10:00:00Z",
              "repository": {"full_name": "me/shop"},
              "subject": {"title": "Faster checkout", "type": "PullRequest",
                          "url": "https://api.github.com/repos/me/shop/pulls/12"}}  # fmt: skip
    env = {**fake_gh([review], prs={"12": {**SHOP_PR, "headRefOid": "abc", "_diff": "diff --git a/x b/x\n"}}),
           "FAKE_FZF_PICK": "1", "FAKE_FZF_KEY": "ctrl-e", "CORRAL_AGENT_CMD": str(agent)}  # fmt: skip
    out = command("corral-ctl", "github-popup", env=env, input="\n").stdout
    assert "It caches carts." in out


def test_my_prs_lists_yours_saying_what_needs_doing(command, fake_gh, tmp_path):
    mine = [{"repository": {"nameWithOwner": "me/shop"}, "number": 12, "title": "Faster checkout",
             "url": "https://github.com/me/shop/pull/12", "isDraft": False},
            {"repository": {"nameWithOwner": "me/web"}, "number": 3, "title": "New header",
             "url": "https://github.com/me/web/pull/3", "isDraft": False}]  # fmt: skip
    prs = {"12": {"statusCheckRollup": [{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "FAILURE"}],
                  "reviewDecision": "", "mergeable": "MERGEABLE"},
           "3": {"statusCheckRollup": [], "reviewDecision": "APPROVED", "mergeable": "MERGEABLE"}}  # fmt: skip
    offered = tmp_path / "offered.log"
    env = {**fake_gh([], prs=prs, mine=mine), "FAKE_FZF_PICK": "0", "FAKE_FZF_LOG": str(offered)}
    assert command("corral-ctl", "my-prs-popup", env=env, input="\n").returncode == 0
    rows = [line.split("\t", 1)[1] for line in offered.read_text().splitlines()]
    assert rows == ["❌ CI failing · me/shop#12 Faster checkout", "✅ approved · me/web#3 New header"]


DRAFTS = (
    "## src/cart.py:42\nWhy cache forever?\n\n## general\nLooks good.\n\n## web/Cart.tsx:7\nMissing key.\n"
)


def drafts_file(repo="me/shop", number="12"):
    from corral import drafts

    path = drafts.path(repo, number)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def test_drafts_are_posted_as_one_review_only_after_you_say_yes(command, fake_gh, tmp_path):
    drafts_file().write_text(DRAFTS)
    env = fake_gh([])
    out = command("corral-ctl", "drafts", "me/shop", "12", env=env, input="p\ny\n").stdout
    assert "2 line comments and a general one" in out and "src/cart.py:42" in out
    posted = json.loads((tmp_path / "posted.json").read_text())
    assert posted["event"] == "COMMENT" and posted["body"] == "Looks good."
    assert [(c["path"], c["line"]) for c in posted["comments"]] == [("src/cart.py", 42), ("web/Cart.tsx", 7)]
    assert "repos/me/shop/pulls/12/reviews" in (tmp_path / "posted-args").read_text()
    assert "Posted to me/shop#12." in out and not drafts_file().exists()  # done: kept aside, not posted twice


def test_no_means_nothing_is_posted_and_the_drafts_stay(command, fake_gh, tmp_path):
    drafts_file().write_text(DRAFTS)
    command("corral-ctl", "drafts", "me/shop", "12", env=fake_gh([]), input="p\nn\n")
    assert not (tmp_path / "posted.json").exists() and drafts_file().read_text() == DRAFTS


def test_when_github_refuses_you_see_why_and_keep_the_drafts(command, fake_gh, tmp_path):
    drafts_file().write_text(DRAFTS)
    env = fake_gh([])
    (tmp_path / "post-fails").write_text("Validation Failed: line must be part of the diff")
    out = command("corral-ctl", "drafts", "me/shop", "12", env=env, input="p\ny\n").stdout
    assert "line must be part of the diff" in out and drafts_file().read_text() == DRAFTS


def test_without_drafts_it_says_how_they_come(command, fake_gh):
    out = command("corral-ctl", "drafts", "me/shop", "12", env=fake_gh([]), input="q\n").stdout
    assert "no drafts for me/shop#12 yet" in out and "Ctrl-S" in out


def test_ctrl_r_in_the_github_list_opens_that_prs_drafts(command, fake_gh, tmp_path):
    drafts_file().write_text(DRAFTS)
    review = {"id": "1", "reason": "review_requested", "updated_at": "2026-12-20T10:00:00Z",
              "repository": {"full_name": "me/shop"},
              "subject": {"title": "Faster checkout", "type": "PullRequest",
                          "url": "https://api.github.com/repos/me/shop/pulls/12"}}  # fmt: skip
    env = {**fake_gh([review]), "FAKE_FZF_PICK": "1", "FAKE_FZF_KEY": "ctrl-r"}
    out = command("corral-ctl", "github-popup", env=env, input="q\n\n").stdout
    assert "Review drafts for me/shop#12" in out and not (tmp_path / "posted.json").exists()


def test_a_review_session_asks_which_style_when_there_are_several(monkeypatch, tmp_path):
    from corral import ctl

    styles = {"review": "Summary and problems.", "security": "Security only.", "tests": "Tests only."}
    offered = tmp_path / "offered.log"
    monkeypatch.setenv("FAKE_FZF_LOG", str(offered))
    monkeypatch.setenv("FAKE_FZF_PICK", "2")
    assert ctl._pick_style(styles) == "Security only."
    assert [line.split("\t")[0] for line in offered.read_text().splitlines()] == [
        "review",
        "security",
        "tests",
    ]
    monkeypatch.setenv("FAKE_FZF_PICK", "0")  # Esc
    assert ctl._pick_style(styles) is None
    assert ctl._pick_style({"review": "Only one."}) == "Only one."  # nothing to choose


def test_usage_shows_days_weeks_and_months_from_the_transcripts(command):
    from datetime import UTC, datetime

    from corral import paths

    today = datetime.now(UTC).strftime("%Y-%m-%dT10:00:00.000Z")
    row = {"type": "assistant", "timestamp": today, "sessionId": "s1", "cwd": "/w/shop", "requestId": "r",
           "message": {"id": "m1", "model": "claude-opus-5-5", "usage": {"output_tokens": 100_000}}}  # fmt: skip
    (paths.PROJECTS_DIR / "-w-shop").mkdir(parents=True, exist_ok=True)
    (paths.PROJECTS_DIR / "-w-shop" / "a.jsonl").write_text(json.dumps(row) + "\n")
    out = command("corral-ctl", "usage").stdout
    assert "Last 14 days" in out and "Last 8 weeks" in out and "Last 6 months" in out
    assert out.split("By project")[0].count("100.0K tokens") == 3  # today, this week, this month
    assert "estimates at API list prices" in out


def test_usage_shows_the_last_30_days_by_project_and_by_model(command):
    from datetime import UTC, datetime

    from corral import paths

    today = datetime.now(UTC).strftime("%Y-%m-%dT10:00:00.000Z")

    def row(mid, cwd, model, out):
        return json.dumps({"type": "assistant", "timestamp": today, "sessionId": "s1", "cwd": cwd, "requestId": "r",
                           "message": {"id": mid, "model": model, "usage": {"output_tokens": out}}})  # fmt: skip

    (paths.PROJECTS_DIR / "-w").mkdir(parents=True, exist_ok=True)
    (paths.PROJECTS_DIR / "-w" / "a.jsonl").write_text("\n".join([
        row("m1", "/w/shop", "claude-opus-5-5", 100_000), row("m2", "/w/notes", "claude-haiku-5-5", 5_000),
    ]) + "\n")  # fmt: skip
    out = command("corral-ctl", "usage").stdout
    projects = out.split("By project, last 30 days")[1].split("\n\n")[0]
    models = out.split("By model, last 30 days")[1].split("\n\n")[0]
    assert projects.index("shop") < projects.index("notes")  # most expensive first
    assert models.index("claude-opus-5-5") < models.index("claude-haiku-5-5")
