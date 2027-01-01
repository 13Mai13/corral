import json
import os
from datetime import UTC, datetime

import pytest

from corral.cost import CostTracker, message_cost, price_for


def touch_all(root, when):
    for f in root.rglob("*.jsonl"):
        os.utime(f, (when.timestamp(), when.timestamp()))


def row(mid, ts, usage, sid="s1", model="claude-opus-5-5", req="r1", typ="assistant"):
    return json.dumps(
        {
            "type": typ,
            "timestamp": ts,
            "sessionId": sid,
            "requestId": req,
            "message": {"id": mid, "model": model, "usage": usage},
        }
    )


def test_price_lookup_prefers_longest_prefix():
    assert price_for("claude-opus-5-5") == (4.0, 20.0, 0.20)
    assert price_for("claude-opus-5") == (5.0, 25.0, 0.50)
    assert price_for("claude-opus-5-5[1m]") == (4.0, 20.0, 0.20)
    assert price_for("claude-haiku-4-5-20251001") == (1.0, 5.0, 0.10)
    assert price_for("gpt-5") is None


def test_message_cost_counts_every_bucket():
    usage = {
        "input_tokens": 1_000_000,
        "output_tokens": 1_000_000,
        "cache_read_input_tokens": 1_000_000,
        "cache_creation": {"ephemeral_5m_input_tokens": 1_000_000, "ephemeral_1h_input_tokens": 1_000_000},
    }
    # 4 + 20 + 0.20 + 4*1.25 + 4*2
    assert message_cost("claude-opus-5-5", usage) == pytest.approx(37.2)


def test_message_cost_fast_mode_and_synthetic():
    usage = {"input_tokens": 1_000_000, "speed": "fast"}
    assert message_cost("claude-opus-5-5", usage) == pytest.approx(8.0)
    assert message_cost("<synthetic>", usage) == 0


def test_cache_creation_without_breakdown_is_5m():
    usage = {"cache_creation_input_tokens": 1_000_000}
    assert message_cost("claude-sonnet-5-5", usage) == pytest.approx(2.5)


def test_tracker_today_only_dedupes_and_splits_by_session(tmp_path):
    proj = tmp_path / "p"
    (proj / "sub" / "subagents").mkdir(parents=True)
    m = {"output_tokens": 100_000}  # $2 on Opus 5.5
    f = proj / "sub" / "a.jsonl"
    f.write_text(
        "\n".join(
            [
                row("m0", "2026-12-10T23:59:59.000Z", m),  # yesterday: ignored
                row("m1", "2026-12-11T01:00:00.000Z", {"output_tokens": 50_000}),
                row("m1", "2026-12-11T01:00:01.000Z", m),  # same message, bigger: replaces
                row("m1", "2026-12-11T01:00:02.000Z", m),  # duplicate: ignored
                row("m2", "2026-12-11T02:00:00.000Z", m, sid="s2"),
                json.dumps({"type": "user", "message": {"content": "usage"}}),
            ]
        )
        + "\n"
    )
    (proj / "sub" / "subagents" / "agent-x.jsonl").write_text(row("m3", "2026-12-11T03:00:00.000Z", m) + "\n")
    now = datetime(2026, 12, 11, 12, tzinfo=UTC)
    touch_all(proj, now)
    t = CostTracker(proj)
    t.refresh(now)
    total, per, ready = t.snapshot()
    assert ready
    assert total == pytest.approx(6.0)
    assert per == pytest.approx({"s1": 4.0, "s2": 2.0})

    # Appending reads only the new part; a half-written line waits for its end.
    with open(f, "a") as fh:
        fh.write(row("m4", "2026-12-11T04:00:00.000Z", m))
    touch_all(proj, now)
    t.refresh(now)
    assert t.snapshot()[0] == pytest.approx(6.0)
    with open(f, "a") as fh:
        fh.write("\n")
    touch_all(proj, now)
    t.refresh(now)
    assert t.snapshot()[0] == pytest.approx(8.0)


def test_tracker_resets_at_utc_midnight(tmp_path):
    proj = tmp_path / "p"
    proj.mkdir()
    (proj / "a.jsonl").write_text(row("m1", "2026-12-11T01:00:00.000Z", {"output_tokens": 100_000}) + "\n")
    touch_all(proj, datetime(2026, 12, 11, 12, tzinfo=UTC))
    t = CostTracker(proj)
    t.refresh(datetime(2026, 12, 11, 12, tzinfo=UTC))
    assert t.snapshot()[0] == pytest.approx(2.0)
    t.refresh(datetime(2026, 12, 12, 0, 5, tzinfo=UTC))
    assert t.snapshot()[0] == 0


def test_the_tracker_also_counts_tokens_with_the_same_dedupe(tmp_path):
    proj = tmp_path / "p"
    (proj / "sub").mkdir(parents=True)
    usage = {"input_tokens": 1_000, "output_tokens": 500, "cache_read_input_tokens": 10_000,
             "cache_creation_input_tokens": 2_000}  # fmt: skip
    (proj / "sub" / "a.jsonl").write_text("\n".join([
        row("m1", "2026-12-11T01:00:00.000Z", usage),
        row("m1", "2026-12-11T01:00:01.000Z", usage),  # the same message again: counted once
        row("m2", "2026-12-11T02:00:00.000Z", {"output_tokens": 7}),
    ]) + "\n")  # fmt: skip
    now = datetime(2026, 12, 11, 12, tzinfo=UTC)
    touch_all(proj, now)
    t = CostTracker(proj)
    t.refresh(now)
    assert t.tokens == 13_507


def test_the_header_amount_for_each_way_of_showing_cost():
    from corral.cost import header_amount

    assert header_amount("dollars", 12.4, 300, 0, ready=True) == "~$12.40 / $300"
    assert header_amount("dollars", 12.4, 300, 0, ready=False) == "counting…"
    assert header_amount("tokens", 12.4, 300, 1_234_567, ready=True) == "1.2M tokens"
    assert header_amount("tokens", 0, 300, 48_200, ready=True) == "48.2K tokens"
    assert header_amount("none", 12.4, 300, 9, ready=True) == ""
