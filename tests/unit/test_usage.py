"""Past usage from the transcripts: each message once, then by day, week or month."""

import json
from datetime import date

from corral.usage import Use, by_period, read_usage


def msg(mid, when, usage, model="claude-opus-5-5", sid="s1", cwd="/w/shop"):
    return json.dumps({"type": "assistant", "timestamp": when, "sessionId": sid, "cwd": cwd, "requestId": "r",
                       "message": {"id": mid, "model": model, "usage": usage}})  # fmt: skip


def test_each_message_is_counted_once_with_its_day_project_session_and_model(tmp_path):
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "a.jsonl").write_text("\n".join([
        msg("m1", "2026-12-20T10:00:00.000Z", {"output_tokens": 50_000}),
        msg("m1", "2026-12-20T10:00:01.000Z", {"output_tokens": 100_000}),  # written again, bigger: that one
        msg("m2", "2026-12-21T09:00:00.000Z", {"input_tokens": 1_000}, model="claude-haiku-5-5", sid="s2",
            cwd="/w/notes"),
        json.dumps({"type": "user", "message": {"content": "hi"}}),
    ]) + "\n")  # fmt: skip
    uses = read_usage(tmp_path, since=date(2026, 12, 1))
    assert [(u.day, u.project, u.session_id, u.model, u.output) for u in uses] == [
        (date(2026, 12, 20), "shop", "s1", "claude-opus-5-5", 100_000),
        (date(2026, 12, 21), "notes", "s2", "claude-haiku-5-5", 0),
    ]
    assert uses[0].cost > 0 and uses[0].tokens == 100_000


def test_older_than_since_is_left_out(tmp_path):
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "a.jsonl").write_text(
        msg("m1", "2026-11-30T23:00:00.000Z", {"output_tokens": 1}) + "\n"
    )
    assert read_usage(tmp_path, since=date(2026, 12, 1)) == []


def use(day, cost, tokens=0):
    return Use(day=day, project="shop", session_id="s", model="m", input=tokens, output=0, cache_read=0,
               cache_write=0, cost=cost)  # fmt: skip


def test_by_day_week_and_month_newest_first_with_empty_days_shown():
    uses = [
        use(date(2026, 12, 28), 2.0, 10),
        use(date(2026, 12, 30), 3.0, 20),
        use(date(2026, 12, 30), 1.0, 5),
    ]
    today = date(2026, 12, 31)
    assert by_period(uses, "day", today, count=3) == [("Thu 31 Dec", 0.0, 0), ("Wed 30 Dec", 4.0, 25),
                                                     ("Tue 29 Dec", 0.0, 0)]  # fmt: skip
    assert by_period(uses, "week", today, count=1) == [("week of 28 Dec", 6.0, 35)]
    assert by_period(uses, "month", today, count=2) == [("December 2026", 6.0, 35), ("November 2026", 0.0, 0)]


def test_a_table_with_the_estimate_and_tokens_or_only_tokens():
    from corral.usage import table

    rows = [("Thu 31 Dec", 12.4, 1_234_567), ("Wed 30 Dec", 0.0, 0)]
    assert table("Last days", rows, "dollars").splitlines() == [
        "Last days",
        "  Thu 31 Dec       ~$12.40     1.2M tokens",
        "  Wed 30 Dec             ·               ·",
    ]
    assert "$" not in table("Last days", rows, "tokens") and "1.2M tokens" in table(
        "Last days", rows, "tokens"
    )


def test_totals_by_project_or_model_biggest_first():
    from corral.usage import by_key

    def u(project, model, cost, tokens):
        return Use(day=date(2026, 12, 30), project=project, session_id="s", model=model, input=tokens, output=0,
                   cache_read=0, cache_write=0, cost=cost)  # fmt: skip

    uses = [u("shop", "claude-opus-5-5", 3.0, 30), u("notes", "claude-haiku-5-5", 0.5, 90),
            u("shop", "claude-haiku-5-5", 1.0, 10)]  # fmt: skip
    assert by_key(uses, lambda x: x.project) == [("shop", 4.0, 40), ("notes", 0.5, 90)]
    assert by_key(uses, lambda x: x.model) == [("claude-opus-5-5", 3.0, 30), ("claude-haiku-5-5", 1.5, 100)]
