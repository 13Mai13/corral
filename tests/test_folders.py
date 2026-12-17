from cc_sidebar import folders


def test_complete_keeps_tilde_and_adds_slash(tmp_path):
    (tmp_path / "code").mkdir()
    (tmp_path / "corne").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "copy.txt").write_text("not a folder")
    assert folders.complete("~/co", str(tmp_path)) == ["~/code/", "~/corne/"]
    assert folders.complete("co", str(tmp_path)) == ["code/", "corne/"]


def test_complete_goes_into_nested_and_absolute_paths(tmp_path):
    (tmp_path / "code" / "agent-multiplexer").mkdir(parents=True)
    assert folders.complete("~/code/ag", str(tmp_path)) == ["~/code/agent-multiplexer/"]
    assert folders.complete(f"{tmp_path}/code/", "/nowhere") == [f"{tmp_path}/code/agent-multiplexer/"]


def test_hidden_folders_only_when_typing_a_dot(tmp_path):
    (tmp_path / ".config").mkdir()
    (tmp_path / "code").mkdir()
    assert folders.complete("~/", str(tmp_path)) == ["~/code/"]
    assert folders.complete("~/.c", str(tmp_path)) == ["~/.config/"]


def test_spaces_in_names(tmp_path):
    (tmp_path / "My Projects").mkdir()
    assert folders.complete("~/My", str(tmp_path)) == ["~/My Projects/"]


def test_missing_parent_completes_to_nothing(tmp_path):
    assert folders.complete("~/nope/x", str(tmp_path)) == []


def test_expand():
    assert folders.expand("~", "/h") == "/h"
    assert folders.expand("~/code/", "/h") == "/h/code"
    assert folders.expand("code", "/h") == "/h/code"
    assert folders.expand("/tmp/x/../y", "/h") == "/tmp/y"
