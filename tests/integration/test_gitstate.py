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
    assert git_state(str(repo), now=100) == GitState("fix-login", True)


def test_a_folder_that_isnt_a_repo(tmp_path):
    assert git_state(str(tmp_path), now=1) is None


def test_git_is_asked_at_most_every_10_seconds_per_folder(repo):
    assert git_state(str(repo), now=1000) == GitState("main", False)
    (repo / "app.py").write_text("changed\n")
    assert git_state(str(repo), now=1005) == GitState("main", False)  # cached: at most 10 s old
    assert git_state(str(repo), now=1011) == GitState("main", True)  # refreshed
