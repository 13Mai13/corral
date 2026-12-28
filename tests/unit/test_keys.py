"""Your own keys, from keys.toml: [sidebar] and [global] tables of action = key(s)."""

from corral import keys


def write(tmp_path, text):
    path = tmp_path / "keys.toml"
    path.write_text(text)
    return path


def test_no_file_means_the_default_keys(tmp_path):
    custom = keys.load(tmp_path / "missing.toml")
    assert custom.sidebar == keys.KEYMAP and custom.globals == keys.GLOBAL_KEYS
    assert custom.problems == []


def test_a_new_key_replaces_the_action_s_keys_and_the_rest_stay(tmp_path):
    custom = keys.load(write(tmp_path, '[sidebar]\npin = "p"\nkill = ["X", "delete"]\n'))
    assert custom.sidebar["p"] == "pin" and "s" not in custom.sidebar
    assert custom.sidebar["X"] == "kill" and custom.sidebar["delete"] == "kill" and "x" not in custom.sidebar
    assert custom.sidebar["j"] == "down"  # untouched
    assert custom.problems == []


def test_global_keys_use_tmux_names(tmp_path):
    custom = keys.load(write(tmp_path, '[global]\nzoom = "M-m"\n'))
    assert custom.globals["M-m"] == "zoom" and "M-z" not in custom.globals
    assert custom.globals["M-Space"] == "toggle"


def test_taking_another_action_s_key_works_and_is_reported(tmp_path):
    custom = keys.load(write(tmp_path, '[sidebar]\npin = "x"\n'))
    assert custom.sidebar["x"] == "pin"
    assert custom.problems == ["sidebar: x was kill, now pin"]


def test_unknown_actions_and_bad_values_are_reported_and_ignored(tmp_path):
    custom = keys.load(write(tmp_path, '[sidebar]\nfly = "y"\npin = 3\n[global]\nnope = "M-n"\n[other]\n'))
    assert custom.sidebar == keys.KEYMAP and custom.globals == keys.GLOBAL_KEYS
    assert custom.problems == [
        "sidebar: no action called fly",
        "sidebar: pin should be a key or a list of keys",
        "global: no action called nope",
        "unknown table [other] (use [sidebar] or [global])",
    ]


def test_a_broken_file_falls_back_to_the_defaults(tmp_path):
    custom = keys.load(write(tmp_path, "[sidebar\n"))
    assert custom.sidebar == keys.KEYMAP
    assert len(custom.problems) == 1 and custom.problems[0].startswith("keys.toml doesn't parse")


def test_the_palette_shows_your_keys(tmp_path):
    custom = keys.load(write(tmp_path, '[sidebar]\npin = "p"\n'))
    pin = next(e for e in keys.palette_entries(custom.sidebar) if e.action == "pin")
    assert pin.key == "p"
