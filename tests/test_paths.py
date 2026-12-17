import json

from corral import paths, sessions


def test_new_setting_names_win_and_old_ones_still_work(monkeypatch):
    monkeypatch.delenv("CORRAL_CAP", raising=False)
    monkeypatch.setenv("CC_SIDEBAR_CAP", "50")
    assert paths.setting("CAP", "300") == "50"
    monkeypatch.setenv("CORRAL_CAP", "75")
    assert paths.setting("CAP", "300") == "75"
    monkeypatch.delenv("CORRAL_CAP")
    monkeypatch.delenv("CC_SIDEBAR_CAP")
    assert paths.setting("CAP", "300") == "300"


def test_events_from_an_old_plugin_are_still_read_newest_wins(tmp_path, monkeypatch):
    new, old = tmp_path / "new", tmp_path / "old"
    new.mkdir()
    old.mkdir()
    monkeypatch.setattr(paths, "EVENTS_DIR", new)
    monkeypatch.setattr(paths, "LEGACY_EVENTS_DIR", old)
    (old / "s1.json").write_text(json.dumps({"event": "Stop", "ts": 100}))
    assert sessions.read_event("s1")["event"] == "Stop"
    (new / "s1.json").write_text(json.dumps({"event": "PreToolUse", "ts": 200}))
    assert sessions.read_event("s1")["event"] == "PreToolUse"
    assert sessions.read_event("missing") is None
