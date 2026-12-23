import json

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


def test_broken_state_file_is_kept_before_being_replaced(tmp_path, monkeypatch):
    ui = tmp_path / "ui.json"
    monkeypatch.setattr(store, "UI_FILE", ui)
    monkeypatch.setattr(store, "STATE_DIR", tmp_path)
    ui.write_text('{"open": [ broken')
    assert store.load()["open"] == []
    assert (tmp_path / "ui.json.broken").read_text() == '{"open": [ broken'
    with store.update() as data:
        data["order"] = ["a"]
    assert json.loads(ui.read_text())["order"] == ["a"]
    assert (tmp_path / "ui.json.broken").exists()


class NoTmux(doctor.Probe):
    def __init__(self):
        super().__init__(which=lambda name: "/bin/claude" if name == "claude" else None)


def test_preflight_stops_without_tmux_and_says_how_to_fix(monkeypatch, capsys):
    monkeypatch.setattr(doctor, "Probe", NoTmux)
    assert launch._preflight() is False
    err = capsys.readouterr().err
    assert "tmux: not installed" in err and "corral doctor" in err
