import math

from corral.sessions import IDLE, PERMISSION, WAITING, WORKING, derive_state, input_is_empty

BORDER = "\x1b[2m" + "─" * 40 + "\x1b[0m"


def test_busy_is_working():
    assert derive_state("busy", 100, None, math.inf) == WORKING


def test_permission_prompt_wins_over_busy():
    ev = {"event": "Notification", "type": "permission_prompt", "ts": 100}
    assert derive_state("busy", 90, ev, math.inf) == PERMISSION


def test_permission_cleared_when_session_moved_on():
    ev = {"event": "Notification", "type": "permission_prompt", "ts": 100}
    assert derive_state("idle", 110, ev, 0) == WAITING


def test_tool_after_permission_is_working():
    ev = {"event": "PostToolUse", "ts": 120}
    assert derive_state("busy", 100, ev, math.inf) == WORKING


def test_finished_unseen_is_waiting_then_idle_once_seen():
    ev = {"event": "Stop", "ts": 200}
    assert derive_state("idle", 199, ev, 150) == WAITING
    assert derive_state("idle", 199, ev, 205) == IDLE


def test_without_plugin_events_session_file_is_enough():
    assert derive_state("idle", 200, None, 150) == WAITING
    assert derive_state("idle", 200, None, 250) == IDLE


def test_empty_prompt_box():
    screen = "\n".join(
        ["❯ /rename old", "  ⎿  Session renamed", BORDER, "\x1b[39m❯ \x1b[0m", BORDER, "  ⏵⏵ auto mode on"]
    )
    assert input_is_empty(screen)


def test_typed_text_in_prompt_box():
    screen = "\n".join([BORDER, "\x1b[39m❯ hello draft", BORDER])
    assert not input_is_empty(screen)


def test_placeholder_counts_as_empty():
    screen = "\n".join([BORDER, '\x1b[39m❯ \x1b[2mTry "create a util"\x1b[0m', BORDER])
    assert input_is_empty(screen)


def test_history_prompt_lines_are_not_the_box():
    screen = "\n".join(["❯ old prompt in history", "output", "no box here"])
    assert not input_is_empty(screen)


def test_background_shell_is_idle_not_working():
    assert derive_state("shell", 100, None, 200) == IDLE


def _s(**kw):
    from corral.sessions import Session

    base = dict(
        pid=1,
        session_id="x",
        cwd="/u/proj",
        name="",
        name_source="",
        status="idle",
        started_at=0,
        status_updated_at=0,
    )
    base.update(kw)
    return Session(**base)


def test_display_name_prefers_given_names_then_title():
    assert _s(name="proj-c2", name_source="derived", title="Shadow checker").display_name == "Shadow checker"
    assert _s(name="Luna", name_source="user", title="Other").display_name == "Luna"
    assert _s(name="Auto pick", name_source="auto", title="Other").display_name == "Auto pick"
    assert _s(name="proj-c2", name_source="derived").display_name == "proj-c2"
    assert _s(name="Luna", name_source="user", pending_name="Luna 2").display_name == "Luna 2"


def test_how_long_reads_like_a_person_would_say_it():
    from corral.sessions import how_long

    assert [how_long(s) for s in (0, 12, 59, 60, 61, 3599, 3600, 5400, 86399, 86400, 200000)] == [
        "0s", "12s", "59s", "1m", "1m", "59m", "1h", "1h", "23h", "1d", "2d",
    ]  # fmt: skip
    assert how_long(-5) == "0s"  # clock skew never shows negative time


def test_what_an_agent_is_doing_reads_short():
    from corral.sessions import activity

    def pre(tool, detail):
        return {"event": "PreToolUse", "tool": tool, "detail": detail}

    assert activity(pre("Bash", "pytest -x tests/checkout")) == "Bash pytest -x tests/checkout"
    assert activity(pre("Edit", "/home/me/shop/app.py")) == "Edit app.py"  # files: just the name
    assert activity(pre("Bash", "git status\n  && git diff")) == "Bash git status && git diff"  # one line
    assert activity(pre("Grep", None)) == "Grep"
    assert activity({"event": "Stop"}) is None  # not running a tool
    assert activity(None) is None


def test_a_working_agent_with_no_activity_for_a_while_may_be_stuck():
    from corral.sessions import IDLE, WORKING, may_be_stuck

    assert may_be_stuck(WORKING, last_active=0.0, now=601.0, after=600.0)
    assert not may_be_stuck(WORKING, last_active=0.0, now=599.0, after=600.0)
    assert not may_be_stuck(IDLE, last_active=0.0, now=9999.0, after=600.0)  # idle is meant to be quiet
    assert not may_be_stuck(WORKING, last_active=0.0, now=9999.0, after=0.0)  # 0 turns it off


def test_elapsed_times_from_ps_in_every_shape():
    from corral.sessions import parse_etime

    assert parse_etime("05:07") == 307
    assert parse_etime("02:05:07") == 7507
    assert parse_etime("3-02:05:07") == 3 * 86400 + 7507
    assert parse_etime("junk") is None
