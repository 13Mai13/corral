from pathlib import Path

from corral import doctor, paths


class FakeProbe(doctor.Probe):
    """A machine described by: installed programs, command outputs, files, newest event time."""

    def __init__(self, tmp: Path, programs=(), outputs=None, files=None, newest=None, env=None):
        super().__init__(
            which=lambda name: f"/bin/{name}" if name in programs else None,
            env=env or {},
            home=tmp,
            now=1_000_000.0,
        )
        self.outputs = outputs or {}
        self.files = {str(tmp / k): v for k, v in (files or {}).items()}
        self.newest = newest

    def run(self, *cmd, timeout=15):
        return self.outputs.get(" ".join(cmd), (127, "not found"))

    def read(self, path):
        return self.files.get(str(path))

    def newest_mtime(self, folder):
        return self.newest


def test_tmux_missing_old_and_fine(tmp_path):
    assert doctor.check_tmux(FakeProbe(tmp_path, programs=["brew"])).status == doctor.FAIL
    assert doctor.check_tmux(FakeProbe(tmp_path, programs=["brew"])).fix == "brew install tmux"
    old = FakeProbe(tmp_path, programs=["tmux"], outputs={"tmux -V": (0, "tmux 3.1c")})
    assert doctor.check_tmux(old).status == doctor.FAIL
    ok = FakeProbe(tmp_path, programs=["tmux"], outputs={"tmux -V": (0, "tmux 3.6a")})
    assert doctor.check_tmux(ok).status == doctor.OK


def test_jq_missing_is_a_failure_with_a_fix(tmp_path):
    c = doctor.check_jq(FakeProbe(tmp_path, programs=["apt-get"]))
    assert c.status == doctor.FAIL and c.fix == "sudo apt-get install jq"


PLUGINS_OK = "Installed plugins:\n\n  ❯ corral@corral\n    Version: 0.1.0\n    Status: ✔ enabled\n"
PLUGINS_OLD = PLUGINS_OK + "\n  ❯ agent-multiplexer@agent-multiplexer\n    Status: ✘ failed to load\n"


def test_plugin_states(tmp_path):
    def check(out):
        return doctor.check_plugin(
            FakeProbe(tmp_path, programs=["claude"], outputs={"claude plugin list": (0, out)})
        )

    assert check(PLUGINS_OK).status == doctor.OK
    assert check(PLUGINS_OLD).status == doctor.WARN and "removes the old one" in check(PLUGINS_OLD).fix
    missing = check("Installed plugins:\n\n  ❯ other@x\n    Status: ✔ enabled\n")
    assert missing.status == doctor.WARN and missing.fix == "corral plugin install"
    assert check(PLUGINS_OK.replace("✔ enabled", "✘ disabled")).status == doctor.WARN


def test_hooks_recent_stale_and_never(tmp_path):
    assert doctor.check_hooks(FakeProbe(tmp_path, newest=1_000_000.0 - 60)).status == doctor.OK
    assert doctor.check_hooks(FakeProbe(tmp_path, newest=1_000_000.0 - 3 * 86400)).status == doctor.WARN
    assert doctor.check_hooks(FakeProbe(tmp_path, newest=None)).status == doctor.INFO


def test_ghostty_option_as_alt(tmp_path):
    env = {"TERM_PROGRAM": "ghostty"}
    good = FakeProbe(
        tmp_path, env=env, files={".config/ghostty/config": "font-size = 13\nmacos-option-as-alt = left\n"}
    )
    assert doctor.check_terminal(good).status == doctor.OK
    bad = FakeProbe(tmp_path, env=env, files={".config/ghostty/config": "font-size = 13\n"})
    assert doctor.check_terminal(bad).status == doctor.WARN
    inside_tmux = FakeProbe(
        tmp_path, programs=["tmux"], env={"TERM_PROGRAM": "tmux"},
        outputs={"tmux display-message -p #{client_termname}": (0, "xterm-ghostty")}, files={},
    )  # fmt: skip
    assert doctor.check_terminal(inside_tmux).status == doctor.WARN


def test_bad_number_settings_are_reported_not_fatal(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "SETTING_ERRORS", [])
    monkeypatch.setenv("CORRAL_WIDTH", "wide")
    assert paths.number_setting("WIDTH", "34", int) == 34
    c = doctor.check_settings(FakeProbe(tmp_path))
    assert c.status == doctor.WARN and "CORRAL_WIDTH='wide'" in c.detail


def test_gh_optional_states(tmp_path, monkeypatch):
    monkeypatch.delenv("CORRAL_GH_POLL", raising=False)
    assert doctor.check_gh(FakeProbe(tmp_path)).status == doctor.INFO
    logged_out = FakeProbe(tmp_path, programs=["gh"], outputs={"gh auth status": (1, "not logged in")})
    assert doctor.check_gh(logged_out).fix == "gh auth login"


def test_a_crashing_check_does_not_hide_the_others(tmp_path, monkeypatch):
    def boom(p):
        raise RuntimeError("nope")

    monkeypatch.setattr(doctor, "CHECKS", [boom, doctor.check_fzf])
    out = doctor.run_checks(FakeProbe(tmp_path))
    assert [c.status for c in out] == [doctor.WARN, doctor.INFO]


def test_render_summary_and_exit_code(tmp_path, monkeypatch):
    checks = [
        doctor.Check("tmux", doctor.FAIL, "missing", "brew install tmux"),
        doctor.Check("fzf", doctor.OK, "installed"),
    ]
    text = doctor.render(checks, color=False)
    assert "✗ tmux" in text and "→ brew install tmux" in text and "1 problem to fix" in text
    monkeypatch.setattr(doctor, "run_checks", lambda: checks)
    assert doctor.main([]) == 1


def test_keys_file_problems_are_warnings(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "KEYS_FILE", tmp_path / "keys.toml")
    assert doctor.check_keys(FakeProbe(tmp_path)).status == doctor.OK
    (tmp_path / "keys.toml").write_text('[sidebar]\npin = "x"\n')
    check = doctor.check_keys(FakeProbe(tmp_path))
    assert check.status == doctor.WARN and "x was kill, now pin" in check.detail


def test_terminal_notifier_is_suggested_on_macos_for_clickable_notifications(tmp_path):
    plain = doctor.check_notifier(FakeProbe(tmp_path, programs=("osascript", "brew")))
    assert plain.status == doctor.INFO and plain.fix == "brew install terminal-notifier"
    assert "click" in plain.detail
    assert (
        doctor.check_notifier(FakeProbe(tmp_path, programs=("osascript", "terminal-notifier"))).status
        == doctor.OK
    )
    assert (
        doctor.check_notifier(FakeProbe(tmp_path, programs=())).status == doctor.INFO
    )  # not macOS: nothing to add


def test_config_file_problems_are_warnings(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "CONFIG_FILE", tmp_path / "config.toml")
    assert doctor.check_config(FakeProbe(tmp_path)).status == doctor.OK
    (tmp_path / "config.toml").write_text("[notifications]\nfinished = 1\n")
    check = doctor.check_config(FakeProbe(tmp_path))
    assert check.status == doctor.WARN and "notifications.finished should be true or false" in check.detail


def test_a_report_never_shows_your_home_folder_or_username():
    home, user = "/Users/jane.doe", "jane.doe"
    text = doctor.sanitize(f"can't write to {home}/.local/state/corral; owner {user}", home, user)
    assert text == "can't write to ~/.local/state/corral; owner <user>"


def test_the_report_lists_versions_checks_and_counts_without_names():
    checks = [
        doctor.Check("tmux", doctor.OK, "3.4"),
        doctor.Check("jq", doctor.FAIL, "missing", "brew install jq"),
    ]
    facts = {"corral": "0.3.0", "python": "3.12.1", "os": "macOS 15.2", "terminal": "ghostty"}
    text = doctor.report(checks, facts, sessions={"working": 2, "idle": 1}, home="/Users/jd", user="jd")
    assert text.startswith("<details><summary>corral doctor --report</summary>")
    assert "| corral | 0.3.0 |" in text and "| terminal | ghostty |" in text
    assert "| ✗ jq | missing | brew install jq |" in text and "| ✓ tmux | 3.4 |  |" in text
    assert "sessions: 3 (working 2, idle 1)" in text
    assert "jd" not in text.replace("<user>", "")


def test_what_limits_the_sidebar_status_from_the_checks():
    C = doctor.Check
    checks = [
        C("jq", doctor.FAIL, "missing: …"),
        C("plugin", doctor.WARN, "the corral plugin isn't installed; no 'asks permission' status", "corral plugin install"),
        C("hooks", doctor.WARN, "the last hook event is 30h old"),
        C("gh", doctor.WARN, "not logged in"),
    ]  # fmt: skip
    assert doctor.status_problems(checks) == ["jq missing", "no plugin"]
    assert doctor.status_problems(
        [C("plugin", doctor.WARN, "the corral plugin is installed but not enabled")]
    ) == ["plugin off"]
    unsure = C("plugin", doctor.WARN, "couldn't list Claude Code plugins")  # not a known problem
    assert doctor.status_problems([unsure, C("jq", doctor.OK, "installed")]) == []


def test_doctor_says_where_review_comments_are_guarded_and_where_not(tmp_path, monkeypatch):
    from corral import store

    monkeypatch.setattr(store, "load", lambda: {"guarded": {}})
    assert doctor.check_review(FakeProbe(tmp_path)).status == doctor.OK
    monkeypatch.setattr(store, "load", lambda: {"guarded": {
        f"{tmp_path}/shop": "installed",
        f"{tmp_path}/web": "not installed: this repo's hooks are in .husky (core.hooksPath)",
    }})  # fmt: skip
    check = doctor.check_review(FakeProbe(tmp_path))
    assert check.status == doctor.WARN
    assert "~/web" in check.detail and ".husky" in check.detail and "~/shop" not in check.detail
    assert "pre-commit" in check.fix
