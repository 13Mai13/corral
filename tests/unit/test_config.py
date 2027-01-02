"""config.toml: settings that aren't keys. For now, [notifications]."""

from corral import config


def load(tmp_path, text):
    path = tmp_path / "config.toml"
    path.write_text(text)
    return config.load(path)


def test_no_file_means_every_notification_with_the_default_sound(tmp_path):
    c = config.load(tmp_path / "missing.toml")
    n = c.notifications
    assert (n.finished, n.permission, n.github, n.spend, n.sound, n.mute) == (
        True,
        True,
        True,
        True,
        "Submarine",
        [],
    )
    assert c.problems == []


def test_events_can_be_turned_off_and_the_sound_changed_or_silenced(tmp_path):
    n = load(tmp_path, '[notifications]\nfinished = false\ngithub = false\nsound = ""\n').notifications
    assert (n.finished, n.permission, n.github, n.spend, n.sound) == (False, True, False, True, "")


def test_muted_folders_expand_the_home_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    n = load(tmp_path, '[notifications]\nmute = ["~/scratch", "/srv/demo/"]\n').notifications
    assert n.mute == [str(tmp_path / "scratch"), "/srv/demo"]
    assert n.muted(str(tmp_path / "scratch" / "sub")) and n.muted("/srv/demo")
    assert not n.muted("/srv/demo-two") and not n.muted(str(tmp_path / "work"))


def test_wrong_values_are_reported_and_the_defaults_kept(tmp_path):
    c = load(tmp_path, '[notifications]\nfinished = "no"\nmute = "~/x"\nloud = true\n[colors]\n')
    assert c.notifications.finished is True and c.notifications.mute == []
    assert c.problems == [
        "notifications.finished should be true or false",
        "notifications.mute should be a list of folders",
        "notifications: no setting called loud",
        "unknown table [colors]",
    ]


def test_a_broken_file_falls_back_to_the_defaults(tmp_path):
    c = load(tmp_path, "[notifications\n")
    assert c.notifications.finished is True
    assert c.problems[0].startswith("config.toml doesn't parse")


def test_when_an_agent_counts_as_maybe_stuck(tmp_path):
    assert config.load(tmp_path / "none.toml").agents.stuck_after == 10
    assert load(tmp_path, "[agents]\nstuck_after = 0\n").agents.stuck_after == 0  # off
    assert load(tmp_path, "[agents]\nstuck_after = 2.5\n").agents.stuck_after == 2.5
    c = load(tmp_path, '[agents]\nstuck_after = "soon"\n')
    assert c.agents.stuck_after == 10 and c.problems == [
        "agents.stuck_after should be minutes (0 turns it off)"
    ]


def test_the_review_marker_is_yours_to_choose(tmp_path):
    assert config.load(tmp_path / "none.toml").review.marker == "TOAGENT:"
    assert load(tmp_path, '[review]\nmarker = "@claude:"\n').review.marker == "@claude:"
    c = load(tmp_path, '[review]\nmarker = ""\n')
    assert c.review.marker == "TOAGENT:" and c.problems == [
        'review.marker should be some text, like "TOAGENT:"'
    ]


def test_how_cost_is_shown_is_yours_to_choose(tmp_path):
    assert config.load(tmp_path / "none.toml").cost.show == "dollars"
    assert load(tmp_path, '[cost]\nshow = "tokens"\n').cost.show == "tokens"
    c = load(tmp_path, '[cost]\nshow = "euros"\n')
    assert c.cost.show == "dollars" and c.problems == ['cost.show should be "dollars", "tokens" or "none"']
