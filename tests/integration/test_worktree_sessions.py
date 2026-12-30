"""Starting a session in its own git worktree, on real repositories."""

import subprocess

import pytest

from corral import worktrees

pytestmark = pytest.mark.integration


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          capture_output=True, text=True, check=True).stdout.strip()  # fmt: skip


@pytest.fixture
def repo(tmp_path):
    d = tmp_path / "shop"
    (d / "web").mkdir(parents=True)
    git(d, "init", "-q", "-b", "main")
    (d / "web" / "app.js").write_text("ok\n")
    git(d, "add", ".")
    git(d, "commit", "-q", "-m", "start")
    return d


def test_a_new_worktree_on_its_own_branch_from_where_you_are(repo, tmp_path):
    path = worktrees.create(str(repo), "Fix login")
    assert path == str(tmp_path / "shop.worktrees" / "fix-login")
    assert git(path, "branch", "--show-current") == "fix-login"
    assert git(path, "rev-parse", "HEAD") == git(repo, "rev-parse", "HEAD")
    assert git(repo, "branch", "--show-current") == "main"  # your checkout is untouched


def test_from_a_subfolder_the_session_starts_in_the_same_subfolder(repo, tmp_path):
    assert worktrees.create(str(repo / "web"), "styles") == str(
        tmp_path / "shop.worktrees" / "styles" / "web"
    )


def test_an_existing_branch_is_checked_out_not_recreated(repo):
    git(repo, "branch", "fix-login")
    path = worktrees.create(str(repo), "fix login")
    assert git(path, "branch", "--show-current") == "fix-login"


def test_a_folder_outside_git_is_refused_saying_why(tmp_path):
    with pytest.raises(worktrees.WorktreeError, match="isn't in a git repository"):
        worktrees.create(str(tmp_path), "x")


def test_the_new_session_popup_offers_a_worktree_and_starts_the_agent_there(
    repo, tmp_path, command, fake_agent_cmd, wait_for
):
    import json
    import os

    from corral import core, paths

    command("corral", "--no-attach")
    paths.HISTORY_FILE.write_text(json.dumps({"project": str(repo)}) + "\n")  # a recent folder
    env = {**os.environ, "FAKE_FZF_PICK": "2"}  # line 1 is "type a path…"; line 2 the repo
    result = command("corral-ctl", "new-popup", env=env, input="fix login\nw\n")
    assert "w: in a new worktree" in result.stdout
    worktree = str(tmp_path / "shop.worktrees" / "fix-login")
    wait_for(
        lambda: [s.cwd for s in core.snapshot().sessions] == [worktree], what="the agent in the worktree"
    )


def test_enter_keeps_the_session_in_the_folder_itself(repo, tmp_path, command, fake_agent_cmd, wait_for):
    import json
    import os

    from corral import core, paths

    command("corral", "--no-attach")
    paths.HISTORY_FILE.write_text(json.dumps({"project": str(repo)}) + "\n")
    command("corral-ctl", "new-popup", env={**os.environ, "FAKE_FZF_PICK": "2"}, input="tidy up\n\n")
    wait_for(lambda: [s.cwd for s in core.snapshot().sessions] == [str(repo)], what="the agent in the repo")
    assert not (tmp_path / "shop.worktrees").exists()
