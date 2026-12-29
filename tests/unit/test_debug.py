"""CORRAL_DEBUG=1: JSON lines in the state folder, to diagnose discovery and pane moves."""

import json

from corral import debug


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_nothing_is_written_unless_you_ask(tmp_path, monkeypatch):
    monkeypatch.delenv("CORRAL_DEBUG", raising=False)
    debug.log("tmux", args=["list-panes"], file=tmp_path / "debug.jsonl")
    assert not (tmp_path / "debug.jsonl").exists()


def test_each_entry_is_one_json_line_with_time_and_process(tmp_path, monkeypatch):
    monkeypatch.setenv("CORRAL_DEBUG", "1")
    f = tmp_path / "debug.jsonl"
    debug.log("tmux", args=["swap-pane", "-s", "%1"], code=0, file=f)
    debug.log("skip", pid=42, why="pid reused", file=f)
    first, second = lines(f)
    assert first["what"] == "tmux" and first["args"] == ["swap-pane", "-s", "%1"] and first["code"] == 0
    assert second == {**second, "what": "skip", "pid": 42, "why": "pid reused"}
    assert {"ts", "proc"} <= set(first)  # when, and which program (sidebar, corral-ctl…)


def test_the_file_is_capped_keeping_one_older_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("CORRAL_DEBUG", "1")
    monkeypatch.setattr(debug, "MAX_BYTES", 300)
    f = tmp_path / "debug.jsonl"
    for i in range(40):
        debug.log("tmux", n=i, file=f)
    assert f.stat().st_size <= 300 + 200
    older = tmp_path / "debug.jsonl.1"
    assert older.exists() and lines(f)[-1]["n"] == 39
