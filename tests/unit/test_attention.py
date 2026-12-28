"""What deserves a desktop notification, from how sessions changed between two looks."""

from types import SimpleNamespace

from corral.attention import to_notify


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
