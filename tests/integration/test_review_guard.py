"""TOAGENT: comments are never committed: corral's plugin stops the agent's commit, and a git
pre-commit hook stops everyone else's."""

import json
import subprocess
from pathlib import Path

import pytest

from corral import paths

pytestmark = pytest.mark.integration

GUARD = Path(__file__).resolve().parents[2] / "plugin" / "hooks" / "guard.sh"


def git(cwd, *args, check=True):
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          capture_output=True, text=True, check=check)  # fmt: skip


@pytest.fixture
def repo(tmp_path):
    d = tmp_path / "shop"
    d.mkdir()
    git(d, "init", "-q", "-b", "main")
    (d / "app.py").write_text("x = 1\n")
    git(d, "add", ".")
    git(d, "commit", "-q", "-m", "start")
    return d


def agent_runs(repo, command):
    """What happens when the agent's Bash tool is about to run `command` in the repo."""
    payload = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Bash",
               "cwd": str(repo), "tool_input": {"command": command}}  # fmt: skip
    return subprocess.run(
        ["sh", str(GUARD)], input=json.dumps(payload), capture_output=True, text=True, timeout=10
    )


def test_the_agent_cant_commit_a_staged_toagent_comment(repo):
    (repo / "app.py").write_text("# TOAGENT: use a dataclass\nx = 1\n")
    git(repo, "add", "app.py")
    result = agent_runs(repo, "git commit -m 'refactor'")
    assert result.returncode == 2  # Claude Code: blocked, and the agent reads why
    assert "TOAGENT:" in result.stderr and "app.py" in result.stderr


def test_nor_with_commit_a_when_the_comment_isnt_staged_yet(repo):
    (repo / "app.py").write_text("# TOAGENT: use a dataclass\nx = 1\n")
    assert agent_runs(repo, "git add -A && git commit -am wip").returncode == 2


def test_clean_commits_other_commands_and_removing_a_comment_go_through(repo):
    (repo / "app.py").write_text("x = 2\n")
    git(repo, "add", "app.py")
    assert agent_runs(repo, "git commit -m ok").returncode == 0
    (repo / "notes.py").write_text("# TOAGENT: later\n")
    assert agent_runs(repo, "git status && pytest").returncode == 0  # not a commit
    (repo / "notes.py").unlink()
    (repo / "app.py").write_text("# TOAGENT: gone soon\nx = 3\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "a marker slipped in before corral")
    (repo / "app.py").write_text("x = 3\n")  # the agent removes it
    git(repo, "add", ".")
    assert agent_runs(repo, "git commit -m 'address review'").returncode == 0


def test_the_guard_uses_your_marker(repo):
    (paths.STATE_DIR / "review-marker").write_text("@claude:\n")
    (repo / "app.py").write_text("# @claude: shorter\nx = 1\n")
    git(repo, "add", "app.py")
    assert agent_runs(repo, "git commit -m x").returncode == 2


def you_commit(repo, message="wip"):
    return git(repo, "commit", "-q", "-m", message, check=False)


def test_with_the_git_hook_your_own_commit_of_a_comment_is_refused(repo):
    from corral.review import install_git_guard

    assert install_git_guard(str(repo)) == "installed"
    (repo / "app.py").write_text("# TOAGENT: use a dataclass\nx = 1\n")
    git(repo, "add", "app.py")
    refused = you_commit(repo)
    assert refused.returncode != 0 and "TOAGENT:" in refused.stderr and "app.py" in refused.stderr
    (repo / "app.py").write_text("x = 2\n")
    git(repo, "add", "app.py")
    assert you_commit(repo).returncode == 0


def test_your_own_pre_commit_hook_still_runs_and_comes_back_when_corrals_goes(repo, tmp_path):
    from corral.review import install_git_guard, remove_git_guard

    hook = repo / ".git" / "hooks" / "pre-commit"
    ran = tmp_path / "ran"
    hook.write_text(f"#!/bin/sh\ntouch {ran}\n")
    hook.chmod(0o755)
    install_git_guard(str(repo))
    assert install_git_guard(str(repo)) == "already"  # twice: nothing more happens
    (repo / "app.py").write_text("x = 2\n")
    git(repo, "add", "app.py")
    assert you_commit(repo).returncode == 0 and ran.exists()  # yours ran after corral's check
    remove_git_guard(str(repo))
    assert hook.read_text() == f"#!/bin/sh\ntouch {ran}\n"  # yours, as it was
    assert not (repo / ".git" / "hooks" / "pre-commit.before-corral").exists()


def test_repos_that_keep_hooks_elsewhere_are_left_alone(repo):
    from corral.review import install_git_guard

    git(repo, "config", "core.hooksPath", ".husky")
    assert install_git_guard(str(repo)).startswith("not installed: this repo's hooks are in .husky")
    assert not (repo / ".husky").exists() and not (repo / ".git" / "hooks" / "pre-commit").exists()


def test_finding_comments_in_a_repo_guards_it_once_and_remembers_it(repo):
    from corral import review, store

    (repo / "app.py").write_text("# TOAGENT: shorter\nx = 1\n")
    review.scan(str(repo))
    assert (repo / ".git" / "hooks" / "pre-commit").exists()
    assert store.load()["guarded"] == {str(repo.resolve()): "installed"}


def test_uninstall_takes_the_git_hooks_out_again(repo, command):
    from corral import review

    (repo / "app.py").write_text("# TOAGENT: shorter\nx = 1\n")
    review.scan(str(repo))
    result = command("corral", "uninstall", "--yes", "--keep-plugin", "--keep-state")
    assert result.returncode == 0 and "pre-commit" in result.stdout
    assert not (repo / ".git" / "hooks" / "pre-commit").exists()
