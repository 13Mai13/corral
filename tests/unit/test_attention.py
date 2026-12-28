"""What deserves a desktop notification, from how sessions changed between two looks."""

from types import SimpleNamespace

from corral.attention import state_key, to_notify


def s(name, state, pane="%1", sid=None):
    return SimpleNamespace(
        session_id=sid or name, display_name=name, state=state, pane_id=pane, asking="", cwd="/work/api"
    )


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
