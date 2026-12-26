import json

import pytest

from corral import doctor, friendly, launch, store


def test_run_logs_and_explains_instead_of_a_traceback(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(friendly, "CRASH_LOG", tmp_path / "crash.log")

    def boom():
        raise ValueError("bad thing")

    assert friendly.run(boom, "corral") == 1
    err = capsys.readouterr().err
    assert "ValueError: bad thing" in err and "corral doctor" in err and "Traceback" not in err
    assert "Traceback" in (tmp_path / "crash.log").read_text()
    assert friendly.run(lambda: 0, "corral") == 0


@pytest.fixture
def state_file(tmp_path, monkeypatch):
    ui = tmp_path / "ui.json"
    monkeypatch.setattr(friendly, "CRASH_LOG", tmp_path / "crash.log")
    monkeypatch.setattr(store, "UI_FILE", ui)
    monkeypatch.setattr(store, "STATE_DIR", tmp_path)
    return ui


@pytest.mark.parametrize(
    "broken", [b'{"open": [ broken', b'{"open": [\r\n', b'["session"]', b'{"open":["\xff"]}']
)
def test_broken_state_file_is_kept_before_being_replaced(tmp_path, state_file, broken):
    state_file.write_bytes(broken)
    assert store.load()["open"] == []
    assert (tmp_path / "ui.json.broken").read_bytes() == broken
    with store.update() as data:
        data["order"] = ["a"]
    assert json.loads(state_file.read_text())["order"] == ["a"]
    assert list(tmp_path.glob("ui.json.broken*")) == [tmp_path / "ui.json.broken"]
    assert (tmp_path / "ui.json.broken").read_bytes() == broken


def test_state_update_preserves_each_distinct_broken_file(tmp_path, state_file):
    for broken in [b'{"pins": [', b'{"order": [', b'{"pins": [']:
        state_file.write_bytes(broken)
        with store.update() as data:
            data["order"] = ["a"]
    copies = sorted(path.read_bytes() for path in tmp_path.glob("ui.json.broken*"))
    assert copies == [b'{"order": [', b'{"pins": [']


def test_state_update_keeps_five_newest_backups(tmp_path, state_file):
    note = tmp_path / "ui.json.broken.notes"
    note.write_text("keep")
    for n in range(12):
        state_file.write_bytes(f"broken {n}".encode())
        store.load()
        with store.update():
            pass
    assert note.read_text() == "keep"
    copies = [p.read_bytes() for p in tmp_path.glob("ui.json.broken*") if p != note]
    assert sorted(copies) == sorted(f"broken {n}".encode() for n in range(7, 12))


def test_backup_failure_is_logged_and_update_continues(tmp_path, state_file):
    state_file.write_bytes(b'{"pins": [')
    (tmp_path / "ui.json.broken").mkdir()  # a backup cannot be saved here
    with store.update() as data:
        assert data["pins"] == []
        data["order"] = ["a"]
    assert json.loads(state_file.read_text())["order"] == ["a"]
    assert "ui.json" in friendly.CRASH_LOG.read_text()


def test_read_failure_is_logged_and_update_continues(state_file, monkeypatch):
    state_file.write_text('{"pins":["old"]}')

    def unreadable(path):
        raise PermissionError("cannot read ui.json")

    monkeypatch.setattr(type(state_file), "read_bytes", unreadable)
    with store.update() as data:
        assert data["pins"] == []
        data["order"] = ["b"]
    assert json.loads(state_file.read_text())["order"] == ["b"]
    assert "cannot read ui.json" in friendly.CRASH_LOG.read_text()


def test_directory_in_place_of_state_file_does_not_crash_sidebar(state_file):
    state_file.mkdir()
    with store.update() as data:
        data["order"] = ["a"]
    assert state_file.is_dir()
    assert "ui.json" in friendly.CRASH_LOG.read_text()


class NoTmux(doctor.Probe):
    def __init__(self):
        super().__init__(which=lambda name: "/bin/claude" if name == "claude" else None)


def test_preflight_stops_without_tmux_and_says_how_to_fix(monkeypatch, capsys):
    monkeypatch.setattr(doctor, "Probe", NoTmux)
    assert launch._preflight() is False
    err = capsys.readouterr().err
    assert "tmux: not installed" in err and "corral doctor" in err
