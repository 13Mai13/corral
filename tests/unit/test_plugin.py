from types import SimpleNamespace

from corral import plugin


class FakeClaude:
    """Answers `claude plugin …` like a machine in a given state, and records what was run."""

    def __init__(self, plugins="", marketplaces="", fail=()):
        self.plugins, self.marketplaces, self.fail, self.calls = plugins, marketplaces, set(fail), []

    def __call__(self, *cmd, timeout=15):
        line = " ".join(cmd)
        self.calls.append(line)
        if line in self.fail:
            return 1, "error: something went wrong"
        if line == "claude plugin list":
            return 0, self.plugins
        if line == "claude plugin marketplace list":
            return 0, self.marketplaces
        return 0, "ok"


def changes(fake):
    return [c for c in fake.calls if not c.endswith(" list")]


def test_install_from_scratch_adds_marketplace_then_plugin(capsys):
    fake = FakeClaude()
    assert plugin.install(fake) == 0
    assert changes(fake) == [
        "claude plugin marketplace add 13Mai13/corral",
        "claude plugin install corral@corral",
    ]


def test_install_replaces_the_old_plugin():
    fake = FakeClaude(
        plugins="  ❯ agent-multiplexer@agent-multiplexer\n", marketplaces="  ❯ agent-multiplexer\n"
    )
    plugin.install(fake)
    assert changes(fake)[:2] == [
        "claude plugin uninstall agent-multiplexer@agent-multiplexer",
        "claude plugin marketplace remove agent-multiplexer",
    ]
    assert changes(fake)[-1] == "claude plugin install corral@corral"


def test_install_is_a_no_op_when_present(capsys):
    fake = FakeClaude(plugins="  ❯ corral@corral\n    Status: ✔ enabled\n", marketplaces="  ❯ corral\n")
    assert plugin.install(fake) == 0
    assert changes(fake) == []
    assert "already installed" in capsys.readouterr().out


def test_install_reports_a_failing_step(capsys):
    fake = FakeClaude(fail={"claude plugin marketplace add 13Mai13/corral"})
    assert plugin.install(fake) == 1
    assert "something went wrong" in capsys.readouterr().out
    assert "claude plugin install corral@corral" not in fake.calls


def test_update_and_uninstall():
    fake = FakeClaude(plugins="  ❯ corral@corral\n", marketplaces="  ❯ corral\n")
    assert plugin.update(fake) == 0
    assert changes(fake) == ["claude plugin marketplace update corral", "claude plugin update corral@corral"]
    fake = FakeClaude(plugins="  ❯ corral@corral\n", marketplaces="  ❯ corral\n")
    assert plugin.uninstall(fake) == 0
    assert changes(fake) == [
        "claude plugin uninstall corral@corral",
        "claude plugin marketplace remove corral",
    ]


def test_sessions_without_events_are_listed():
    a, b = SimpleNamespace(session_id="a"), SimpleNamespace(session_id="b")
    assert plugin.not_reporting([a, b], lambda sid: {"event": "Stop"} if sid == "a" else None) == [b]


def test_the_plugin_guards_every_bash_command_against_committing_review_comments():
    import json
    from pathlib import Path

    hooks = json.loads((Path(__file__).resolve().parents[2] / "plugin/hooks/hooks.json").read_text())["hooks"]
    bash = [h for entry in hooks["PreToolUse"] if entry.get("matcher") == "Bash" for h in entry["hooks"]]
    assert any(h["command"].endswith('/hooks/guard.sh"') for h in bash)
