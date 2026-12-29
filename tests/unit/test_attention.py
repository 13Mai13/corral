"""What deserves a desktop notification, from how sessions changed between two looks."""

from types import SimpleNamespace

from corral.attention import state_key, to_notify


def s(name, state, pane="%1", sid=None):
    return SimpleNamespace(
        session_id=sid or name, display_name=name, state=state, pane_id=pane, asking="", cwd="/work/api",
        stuck=False, asked_at=0.0, status_updated_at=0.0, last_active=0.0,
    )  # fmt: skip


def test_a_background_agent_that_finishes_is_announced():
    before = {"api": "working"}
    assert to_notify(before, [s("api", "waiting", pane="%2")], stage="%9") == [
        ("✅ api finished", "ready for you", "%2")
    ]


def test_nothing_for_the_one_on_stage_you_are_watching():
    assert to_notify({"api": "working"}, [s("api", "waiting", pane="%2")], stage="%2") == []


def test_only_the_moment_it_finishes_not_every_look_after():
    assert to_notify({"api": "waiting"}, [s("api", "waiting")], stage=None) == []


def test_not_for_sessions_seen_for_the_first_time():
    assert to_notify({}, [s("api", "waiting")], stage=None) == []  # e.g. when corral starts


def test_finished_and_already_seen_is_not_news():
    assert to_notify({"api": "working"}, [s("api", "idle")], stage=None) == []


def test_a_permission_request_is_announced_with_what_it_asks():
    asking = s("api", "permission", pane="%2")
    asking.asking = "Claude needs your permission to use Bash"  # the hook's message
    assert to_notify({"api": "working"}, [asking], stage="%9") == [
        ("🔴 api needs you", "Claude needs your permission to use Bash", "%2")
    ]


def test_a_permission_request_without_details_still_says_so():
    assert to_notify({"api": "working"}, [s("api", "permission")], stage=None) == [
        ("🔴 api needs you", "it's asking for permission", "%1")
    ]


def test_a_permission_request_is_announced_once():
    assert to_notify({"api": "permission"}, [s("api", "permission")], stage=None) == []


def test_turned_off_events_and_muted_folders_stay_quiet():
    from corral.config import Notifications

    before = {"done": "working", "asks": "working"}
    now = [s("done", "waiting"), s("asks", "permission")]
    assert [t for t, *_ in to_notify(before, now, None, Notifications(finished=False))] == [
        "🔴 asks needs you"
    ]
    assert [t for t, *_ in to_notify(before, now, None, Notifications(permission=False))] == [
        "✅ done finished"
    ]
    assert to_notify(before, now, None, Notifications(mute=["/work"])) == []


def test_do_not_disturb_holds_notifications_and_sums_them_up_after():
    from corral.attention import hold_or_send

    events = [("✅ api finished", "ready for you", "%1"), ("🔴 web needs you", "allow?", "%2")]
    send, held = hold_or_send(events, now=100.0, quiet_until=200.0, held=[])
    assert send == [] and held == ["✅ api finished", "🔴 web needs you"]
    send, held = hold_or_send([], now=300.0, quiet_until=200.0, held=held)
    assert send == [("🔕 While you were away", "✅ api finished · 🔴 web needs you", None)] and held == []


def test_a_long_summary_says_how_many_more():
    from corral.attention import hold_or_send

    held = [f"✅ s{i} finished" for i in range(6)]
    (summary,), _ = hold_or_send([], now=1.0, quiet_until=0.0, held=held)
    assert summary[1] == "✅ s0 finished · ✅ s1 finished · ✅ s2 finished · and 3 more"


def test_without_do_not_disturb_notifications_go_straight_out():
    from corral.attention import hold_or_send

    events = [("✅ api finished", "ready for you", "%1")]
    assert hold_or_send(events, now=1.0, quiet_until=0.0, held=[]) == (events, [])


def test_an_agent_that_may_be_stuck_is_announced_once_and_finishing_after_still_counts():
    from corral.config import Notifications

    quiet = s("api", "working")
    quiet.stuck = True
    assert to_notify({"api": "working"}, [quiet], None) == [
        ("🟠 api may be stuck", "no activity for a while", "%1")
    ]
    assert to_notify({"api": "stuck"}, [quiet], None) == []  # once
    assert to_notify({"api": "working"}, [quiet], None, Notifications(stuck=False)) == []
    assert to_notify({"api": "stuck"}, [s("api", "waiting")], None)[0][0] == "✅ api finished"
    assert state_key(quiet) == "stuck" and state_key(s("api", "idle")) == "idle"


def test_the_short_status_counts_who_needs_you_and_who_works():
    from corral.attention import short_status

    sessions = [s("a", "permission"), s("b", "waiting"), s("c", "waiting"), s("d", "working"), s("e", "idle")]
    sessions[3].stuck = False
    assert short_status(sessions) == "🔴1 🟡2 🟢1"
    quiet = s("f", "working")
    quiet.stuck = True
    assert short_status([quiet]) == "🟠1"
    assert short_status([s("e", "idle")]) == ""  # nothing to say: the status line stays clean


def test_the_same_permission_request_never_notifies_twice_even_if_its_state_flickers():
    asking = s("api", "permission")
    asking.asked_at = 500.0
    announced = {}
    assert len(to_notify({"api": "working"}, [asking], None, announced=announced)) == 1
    # the session file briefly says it moved on, then the same request shows again
    assert to_notify({"api": "working"}, [asking], None, announced=announced) == []
    asking.asked_at = 900.0  # a new request
    assert len(to_notify({"api": "working"}, [asking], None, announced=announced)) == 1


def test_the_same_finish_never_notifies_twice():
    done = s("api", "waiting")
    done.status_updated_at = 700.0
    announced = {}
    assert len(to_notify({"api": "working"}, [done], None, announced=announced)) == 1
    assert to_notify({"api": "working"}, [done], None, announced=announced) == []


def test_the_degraded_status_line_says_what_and_where_to_look():
    from corral.attention import degraded_line

    assert degraded_line([], silent=0) == ""
    assert degraded_line(["jq missing"], silent=0) == "⚠ no 'asks' status: jq missing\n  run corral doctor"
    assert degraded_line([], silent=2) == "⚠ 2 not reporting status\n  run corral doctor"
    assert degraded_line(["no plugin"], silent=3).startswith("⚠ no 'asks' status: no plugin")
    for line in degraded_line(["plugin off"], 0).splitlines() + degraded_line([], 12).splitlines():
        assert len(line) <= 32  # fits the sidebar


def test_a_session_working_for_a_while_without_a_single_hook_event_is_not_reporting():
    from corral.attention import not_reporting

    quiet, fine, fresh = s("quiet", "working"), s("fine", "working"), s("fresh", "working")
    quiet.reporting, fine.reporting, fresh.reporting = False, True, False
    quiet.state_since, fine.state_since, fresh.state_since = 90.0, 90.0, 99.0
    idle = s("idle", "idle")
    idle.reporting = False  # a session nobody has typed into yet has no events either: fine
    assert [x.display_name for x in not_reporting([quiet, fine, fresh, idle], now=100.0)] == ["quiet"]
