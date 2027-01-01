"""Your open PRs at a glance: CI, reviews, draft, conflicts; and what changed since the last look."""

from corral.mine import MyPR, changes, ci_state, row

PASS = {"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "SUCCESS"}
FAIL = {"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "FAILURE"}
RUNNING = {"__typename": "CheckRun", "status": "IN_PROGRESS", "conclusion": ""}
SKIPPED = {"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "SKIPPED"}
STATUS_PENDING = {"__typename": "StatusContext", "state": "PENDING"}


def test_ci_is_failing_if_anything_failed_then_running_then_passing():
    assert ci_state([PASS, FAIL, RUNNING]) == "failing"
    assert ci_state([PASS, RUNNING]) == "running"
    assert ci_state([PASS, STATUS_PENDING]) == "running"
    assert ci_state([PASS, SKIPPED]) == "passing"
    assert ci_state([]) == "none"


def pr(**kw):
    base = dict(repo="me/shop", number="12", title="Faster checkout", url="u", draft=False, ci="passing",
                review="", mergeable="MERGEABLE")  # fmt: skip
    return MyPR(**{**base, **kw})


def test_a_row_says_what_needs_doing_first():
    assert row(pr(ci="failing")) == "❌ CI failing · me/shop#12 Faster checkout"
    assert row(pr(mergeable="CONFLICTING")) == "🔀 conflicts · me/shop#12 Faster checkout"
    assert row(pr(review="CHANGES_REQUESTED")) == "✋ changes requested · me/shop#12 Faster checkout"
    assert row(pr(review="APPROVED")) == "✅ approved · me/shop#12 Faster checkout"
    assert row(pr(ci="running")) == "⏳ CI running · me/shop#12 Faster checkout"
    assert row(pr(draft=True)) == "📝 draft · me/shop#12 Faster checkout"
    assert row(pr()) == "👀 waiting for review · me/shop#12 Faster checkout"


def test_changes_worth_a_notification_and_only_once():
    before = {"me/shop#12": "running|", "me/shop#13": "passing|"}
    now = [pr(ci="failing"), pr(number="13", review="APPROVED"), pr(number="14")]
    assert changes(before, now) == [
        ("❌ CI failed", "me/shop#12 Faster checkout"),
        ("✅ Approved", "me/shop#13 Faster checkout"),
    ]  # #14 is new: nothing to compare with
    seen = {f"{p.repo}#{p.number}": f"{p.ci}|{p.review}" for p in now}
    assert changes(seen, now) == []


def test_a_rows_short_form_is_the_number_and_what_needs_doing():
    from corral.mine import short

    assert short(pr(ci="failing")) == "#12 ❌"
    assert short(pr(review="APPROVED")) == "#12 ✅"
    assert short(pr(draft=True)) == "#12 📝"
