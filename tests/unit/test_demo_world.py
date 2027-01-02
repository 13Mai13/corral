"""The demo's sample sessions are from earlier today, whatever the time: just after midnight too."""

import json
from datetime import UTC, datetime

from corral.demo import World


def test_sample_sessions_are_from_today_even_just_after_midnight(tmp_path):
    world = World(tmp_path / "demo")
    world.create()
    midnight = datetime(2027, 1, 2, tzinfo=UTC).timestamp()
    world.seed_closed_sessions(now=midnight + 600)  # 00:10 UTC: "2 hours ago" would be yesterday
    stamps = [
        json.loads(line)["timestamp"]
        for f in (world.claude / "projects").rglob("*.jsonl")
        for line in f.read_text().splitlines()
        if '"timestamp"' in line
    ]
    assert stamps and all(s.startswith("2027-01-02") for s in stamps), sorted(stamps)[:3]
