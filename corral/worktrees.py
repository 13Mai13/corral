"""A session in its own git worktree: an isolated checkout on its own branch, next to the repo
(`<repo>.worktrees/<name>`), so agents working on the same repo never edit the same files."""

import os
import re
import unicodedata


def branch_name(name: str) -> str:
    """A git branch name from a session name: lower case, words joined by `-`."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    words = re.findall(r"[a-z0-9]+", plain.lower())
    return "-".join(words)[:60] or "session"


def worktree_path(repo_root: str, branch: str) -> str:
    """Where the worktree goes: next to the repo, never on a folder that already exists."""
    base = os.path.join(
        os.path.dirname(repo_root.rstrip(os.sep)), os.path.basename(repo_root.rstrip(os.sep)) + ".worktrees"
    )
    path, n = os.path.join(base, branch), 1
    while os.path.exists(path):
        n += 1
        path = os.path.join(base, f"{branch}-{n}")
    return path


class WorktreeError(Exception):
    """Why a worktree couldn't be made, in words for the person who asked."""


def create(folder: str, name: str) -> str:
    """Make a worktree for a session named `name`, from the repo `folder` is in: on a new branch
    from the current commit (or the existing branch of that name). Returns the folder to start
    the session in: the worktree, or the same subfolder in it."""
    import subprocess

    from . import gitstate

    root = gitstate.repo_root(folder)
    if not root:
        raise WorktreeError(f"{folder} isn't in a git repository")
    branch = branch_name(name)
    path = worktree_path(root, branch)
    exists = subprocess.run(["git", "-C", root, "rev-parse", "--verify", "-q", f"refs/heads/{branch}"],
                            capture_output=True).returncode == 0  # fmt: skip
    args = ["worktree", "add", path, branch] if exists else ["worktree", "add", "-b", branch, path]
    res = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True)
    if res.returncode != 0:
        raise WorktreeError(res.stderr.strip() or "git worktree add failed")
    sub = os.path.relpath(os.path.realpath(folder), os.path.realpath(root))
    inside = os.path.join(path, sub) if sub != "." else path
    return inside if os.path.isdir(inside) else path
