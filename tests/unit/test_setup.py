from pathlib import Path

from corral import doctor, setup


class Machine(doctor.Probe):
    def __init__(self, home: Path, programs, outputs=None, env=None):
        super().__init__(
            which=lambda n: f"/bin/{n}" if n in programs else None, env=env or {}, home=home, now=1e6
        )
        self.outputs, self.calls = outputs or {}, []

    def run(self, *cmd, timeout=15):
        self.calls.append(" ".join(cmd))
        return self.outputs.get(" ".join(cmd), (0, ""))

    def newest_mtime(self, folder):
        return 1e6 - 60

    def writable(self, folder):
        return True


def wizard(machine, answers):
    said = []
    it = iter(answers)
    return setup.Wizard(machine, ask=lambda q: next(it, ""), say=said.append), said


GOOD = {"tmux -V": (0, "tmux 3.6a"), "claude --version": (0, "2.1 (Claude Code)"),
        "claude plugin list": (0, "  ❯ corral@corral\n    Status: ✔ enabled\n"), "gh auth status": (0, "")}  # fmt: skip


def test_offers_brew_for_missing_tools(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "MARKER", tmp_path / "setup-done")
    monkeypatch.delenv("CORRAL_GH_POLL")  # GitHub features on, so gh is offered too
    m = Machine(tmp_path, programs={"brew", "claude"}, outputs=GOOD)
    w, said = wizard(m, answers=["y"])
    w.run()
    assert "brew install tmux jq fzf gh" in m.calls


def test_adds_ghostty_option_as_alt_when_asked(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "MARKER", tmp_path / "setup-done")
    cfg = tmp_path / ".config/ghostty/config"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("font-size = 13\n")
    m = Machine(
        tmp_path,
        programs={"tmux", "claude", "jq", "fzf", "gh"},
        outputs=GOOD,
        env={"TERM_PROGRAM": "ghostty"},
    )
    w, said = wizard(m, answers=["y"])
    assert w.run() is True
    assert setup.GHOSTTY_LINE in cfg.read_text() and cfg.read_text().startswith("font-size = 13")


def test_blocked_setup_says_what_is_left_and_does_not_mark_done(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "MARKER", tmp_path / "setup-done")
    m = Machine(tmp_path, programs={"claude"}, outputs=GOOD)  # no tmux, no brew
    w, said = wizard(m, answers=[])
    assert w.run() is False
    assert any("Still needed" in s for s in said) and not (tmp_path / "setup-done").exists()


def test_all_good_shows_the_tour_and_marks_done(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "MARKER", tmp_path / "setup-done")
    m = Machine(tmp_path, programs={"tmux", "claude", "jq", "fzf", "gh"}, outputs=GOOD)
    w, said = wizard(m, answers=[])
    assert w.run() is True
    assert any("press n to start your first session" in s for s in said)
    assert (tmp_path / "setup-done").exists()
    assert not [c for c in m.calls if c.startswith(("brew", "claude plugin install"))]


def test_declining_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "MARKER", tmp_path / "setup-done")
    m = Machine(tmp_path, programs={"brew", "claude"}, outputs={**GOOD, "claude plugin list": (0, "")})
    w, _ = wizard(m, answers=["n", "n"])
    w.run()
    assert not [
        c
        for c in m.calls
        if c.startswith(("brew install", "claude plugin install", "claude plugin marketplace add"))
    ]
