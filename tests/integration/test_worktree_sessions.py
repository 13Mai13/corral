"""Starting a session in its own git worktree, on real repositories."""

import os
import subprocess
from pathlib import Path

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


@pytest.fixture
def with_remote(repo, tmp_path):
    """The repo, cloned from a remote that has a branch the clone hasn't checked out."""
    remote = tmp_path / "remote.git"
    git(tmp_path, "clone", "-q", "--bare", str(repo), str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", str(remote), str(other))
    git(other, "switch", "-q", "-c", "their-feature")
    git(other, "commit", "-q", "--allow-empty", "-m", "theirs")
    git(other, "push", "-q", "origin", "their-feature")
    git(repo, "fetch", "-q", "origin")
    return repo


def test_branches_lists_yours_newest_first_then_remote_only_ones(with_remote):
    repo = with_remote
    git(repo, "branch", "older")
    git(repo, "switch", "-q", "-c", "newer")
    later = {**__import__("os").environ, "GIT_COMMITTER_DATE": "2030-01-01T00:00:00"}  # clearly newest
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                    "--allow-empty", "-m", "new work"], env=later, check=True)  # fmt: skip
    git(repo, "switch", "-q", "main")
    assert worktrees.branches(str(repo)) == ["newer", "main", "older", "origin/their-feature"]


def test_a_worktree_on_a_branch_you_picked(with_remote, tmp_path):
    repo = with_remote
    git(repo, "branch", "fix-cart")
    path = worktrees.create(str(repo), "cart work", branch="fix-cart")
    assert git(path, "branch", "--show-current") == "fix-cart"
    remote = worktrees.create(str(repo), "review theirs", branch="origin/their-feature")
    assert git(remote, "branch", "--show-current") == "their-feature"  # a local branch tracking it
    assert git(remote, "rev-parse", "--abbrev-ref", "@{upstream}") == "origin/their-feature"


def test_b_in_the_popup_starts_the_session_on_a_branch_you_pick(
    repo, tmp_path, command, fake_agent_cmd, wait_for
):
    import json
    import os

    from corral import core, paths

    git(repo, "switch", "-q", "-c", "fix-cart")
    later = {**__import__("os").environ, "GIT_COMMITTER_DATE": "2030-01-01T00:00:00"}
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "cart work",
        ],
        env=later,
        check=True,
    )  # fmt: skip  (the newest: first)
    git(repo, "switch", "-q", "main")
    command("corral", "--no-attach")
    paths.HISTORY_FILE.write_text(json.dumps({"project": str(repo)}) + "\n")
    offered = tmp_path / "offered.log"
    env = {**os.environ, "FAKE_FZF_PICK": "2", "FAKE_FZF_LOG": str(offered)}  # the repo; then fix-cart
    command("corral-ctl", "new-popup", env=env, input="cart review\nb\n")
    assert "+ a new branch: cart-review\nfix-cart\nmain" in offered.read_text()
    worktree = str(tmp_path / "shop.worktrees" / "fix-cart")
    wait_for(lambda: [s.cwd for s in core.snapshot().sessions] == [worktree], what="the agent on fix-cart")
    assert git(worktree, "branch", "--show-current") == "fix-cart"


def test_i_starts_an_agent_on_one_of_your_issues_in_a_worktree_of_your_clone(
    repo, tmp_path, command, fake_gh, fake_agent_cmd, wait_for
):
    import json

    from corral import core, paths

    git(repo, "remote", "add", "origin", "git@github.com:me/shop.git")
    command("corral", "--no-attach")
    paths.HISTORY_FILE.write_text(json.dumps({"project": str(repo)}) + "\n")  # your clone is a recent folder
    issues = [{"repository": {"nameWithOwner": "me/shop"}, "number": 42, "title": "Checkout is slow",
               "url": "https://github.com/me/shop/issues/42"}]  # fmt: skip
    offered = tmp_path / "offered.log"
    env = {**fake_gh([], issues=issues), "FAKE_FZF_PICK": "1", "FAKE_FZF_LOG": str(offered)}
    command("corral-ctl", "issues-popup", env=env, input="w\n")
    assert "me/shop#42  Checkout is slow" in offered.read_text()
    worktree = str(tmp_path / "shop.worktrees" / "42-checkout-is-slow")
    wait_for(
        lambda: [s.cwd for s in core.snapshot().sessions] == [worktree], what="the agent in the worktree"
    )
    (session,) = core.snapshot().sessions
    transcript = "".join(f.read_text() for f in paths.PROJECTS_DIR.glob(f"*/{session.session_id}.jsonl"))
    assert "gh issue view 42 -R me/shop --comments" in transcript  # it got the issue prompt


def test_corrals_worktrees_are_listed_with_what_stops_their_removal(repo, tmp_path):
    worktrees.create(str(repo), "done work")
    busy = worktrees.create(str(repo), "in use")
    dirty = worktrees.create(str(repo), "half done")
    Path(dirty, "new.py").write_text("x = 1\n")  # not committed
    git(repo, "worktree", "add", "-q", str(tmp_path / "mine"), "-b", "mine")  # yours, not corral's
    listed = worktrees.corral_worktrees(str(repo))
    assert [w.branch for w in listed] == ["done-work", "half-done", "in-use"]
    reasons = {w.branch: worktrees.why_keep(w.path, running=[busy]) for w in listed}
    assert reasons == {
        "done-work": None,
        "half-done": "uncommitted changes (1 file)",
        "in-use": "a session runs in it",
    }


def test_removing_a_worktree_keeps_its_branch_and_never_forces(repo):
    path = worktrees.create(str(repo), "done work")
    git(path, "commit", "-q", "--allow-empty", "-m", "the work")
    worktrees.remove(path)
    assert not os.path.exists(path)
    assert git(repo, "log", "-1", "--format=%s", "done-work") == "the work"  # committed work kept
    dirty = worktrees.create(str(repo), "half done")
    Path(dirty, "new.py").write_text("x = 1\n")
    with pytest.raises(worktrees.WorktreeError, match="uncommitted"):
        worktrees.remove(dirty)
    assert os.path.exists(f"{dirty}/new.py")


def test_the_worktrees_popup_removes_a_clean_one_after_asking(repo, command, tmp_path):
    done = worktrees.create(str(repo), "done work")
    half = worktrees.create(str(repo), "half done")
    Path(half, "new.py").write_text("x = 1\n")
    offered = tmp_path / "offered.log"
    env = {**os.environ, "FAKE_FZF_PICK": "1", "FAKE_FZF_LOG": str(offered)}
    out = command("corral-ctl", "worktrees", str(repo), env=env, input="y\n").stdout
    assert (
        "done-work" in offered.read_text()
        and "half-done  · uncommitted changes (1 file)" in offered.read_text()
    )
    assert not os.path.exists(done) and git(repo, "branch", "--list", "done-work")  # gone; branch kept
    assert "removed" in out


def test_the_worktrees_popup_refuses_one_with_uncommitted_work(repo, command):
    half = worktrees.create(str(repo), "half done")
    Path(half, "new.py").write_text("x = 1\n")
    out = command(
        "corral-ctl", "worktrees", str(repo), env={**os.environ, "FAKE_FZF_PICK": "1"}, input="y\n"
    ).stdout
    assert "kept: uncommitted changes" in out and os.path.exists(f"{half}/new.py")


def test_no_means_nothing_is_removed(repo, command):
    done = worktrees.create(str(repo), "done work")
    command("corral-ctl", "worktrees", str(repo), env={**os.environ, "FAKE_FZF_PICK": "1"}, input="n\n")
    assert os.path.exists(done)
