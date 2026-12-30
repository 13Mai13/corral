"""A session in its own git worktree: the branch and folder a name becomes."""

from corral.worktrees import branch_name, worktree_path


def test_a_session_name_becomes_a_branch_name():
    assert branch_name("Fix login bug!") == "fix-login-bug"
    assert branch_name("  api: rate limiter v2 ") == "api-rate-limiter-v2"
    assert branch_name("ünïcode & co") == "unicode-co"
    assert branch_name("") == "session"


def test_the_worktree_sits_next_to_the_repo_and_never_on_an_existing_folder(tmp_path):
    repo = tmp_path / "shop"
    assert worktree_path(str(repo), "fix-login") == str(tmp_path / "shop.worktrees" / "fix-login")
    (tmp_path / "shop.worktrees" / "fix-login").mkdir(parents=True)
    assert worktree_path(str(repo), "fix-login") == str(tmp_path / "shop.worktrees" / "fix-login-2")
