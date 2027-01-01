"""git_state on real repositories."""

import subprocess

import pytest

from corral.gitstate import GitState, git_state

pytestmark = pytest.mark.integration


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    d = tmp_path / "shop"
    d.mkdir()
    git(d, "init", "-q", "-b", "main")
    git(d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "start")
    return d


def test_a_clean_repo_on_main(repo):
    assert git_state(str(repo), now=1) == GitState("main", False)


def test_changes_and_branches_show_up_once_the_cache_expires(repo):
    git(repo, "switch", "-q", "-c", "fix-login")
    (repo / "app.py").write_text("print('hi')\n")
    state = git_state(str(repo), now=100)
    assert (state.branch, state.dirty) == ("fix-login", True)


def test_a_folder_that_isnt_a_repo(tmp_path):
    assert git_state(str(tmp_path), now=1) is None


def test_git_is_asked_at_most_every_10_seconds_per_folder(repo):
    assert git_state(str(repo), now=1000) == GitState("main", False)
    (repo / "app.py").write_text("changed\n")
    assert git_state(str(repo), now=1005) == GitState("main", False)  # cached: at most 10 s old
    state = git_state(str(repo), now=1011)
    assert (state.branch, state.dirty) == ("main", True)  # refreshed


def test_a_sessions_changes_are_its_branch_its_edits_and_its_new_files(repo):
    from corral.gitstate import changed_files

    (repo / "untouched.py").write_text("# TOAGENT: not part of this work\n")
    (repo / "edited.py").write_text("x = 1\n")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
    git(repo, "switch", "-q", "-c", "feature")
    (repo / "committed.py").write_text("y = 2\n")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "on the branch")
    (repo / "edited.py").write_text("x = 2\n")  # not committed yet
    (repo / "brand_new.py").write_text("z = 3\n")  # not even added
    assert changed_files(str(repo)) == ["brand_new.py", "committed.py", "edited.py"]  # from the repo's root


def test_on_the_main_branch_only_uncommitted_and_new_files_count(repo):
    from corral.gitstate import changed_files

    (repo / "new.py").write_text("a = 1\n")
    assert changed_files(str(repo)) == ["new.py"]


def test_outside_a_repo_nothing_counts(tmp_path):
    from corral.gitstate import changed_files

    assert changed_files(str(tmp_path)) == []


def test_uncommitted_changes_are_counted_in_files_and_lines(repo):
    (repo / "app.py").write_text("a\nb\nc\n")
    git(repo, "add", "app.py")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "app")
    (repo / "app.py").write_text("a\nB\nc\nd\n")  # one line changed, one added
    (repo / "new.py").write_text("x\n")  # untracked: a file, no lines yet
    state = git_state(str(repo), now=100)
    assert (state.files, state.added, state.removed) == (2, 2, 1)


def test_a_folders_repo_root_is_remembered_by_the_background_refresh(repo):
    from corral import gitstate

    (repo / "web").mkdir()
    assert gitstate.cached_root(str(repo / "web")) is None  # not looked up yet: never runs git itself
    gitstate.git_state(str(repo / "web"), now=1)
    assert gitstate.cached_root(str(repo / "web")) == gitstate.repo_root(str(repo))


def test_the_changes_of_a_session_are_its_branch_its_edits_and_its_new_files(repo, command):
    (repo / "untouched.py").write_text("same = 1\n")
    (repo / "edited.py").write_text("x = 1\n")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
    git(repo, "switch", "-q", "-c", "feature")
    (repo / "committed.py").write_text("y = 2\n")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "on the branch")
    (repo / "edited.py").write_text("x = 2\n")  # not committed
    (repo / "uv.lock").write_text("lock\n" * 50)  # new, generated
    out = command("corral-ctl", "changes", str(repo)).stdout
    assert out.splitlines()[0].startswith("shop: changes on feature")
    assert "source         2 files" in out and "generated      1 file" in out
    for seen in ("+y = 2", "-x = 1", "+x = 2", "+lock"):
        assert seen in out
    assert "untouched.py" not in out
    index = subprocess.run(
        ["git", "-C", str(repo), "diff", "--cached", "--name-only"], capture_output=True, text=True
    )
    assert index.stdout == ""  # looking changes nothing


def test_changes_outside_a_repo_says_so(tmp_path, command):
    out = command("corral-ctl", "changes", str(tmp_path)).stdout
    assert "isn't in a git repository" in out
