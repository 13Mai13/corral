"""A session in its own git worktree: an isolated checkout on its own branch, next to the repo
(`<repo>.worktrees/<name>`), so agents working on the same repo never edit the same files."""

import os
import re
import unicodedata
from dataclasses import dataclass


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


def _git(root: str, *args: str) -> str:
    import subprocess

    res = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True)
    return res.stdout if res.returncode == 0 else ""


def branches(folder: str) -> list[str]:
    """Branches to start a session on: yours, most recent commit first, then remote ones you
    don't have locally (as `origin/name`)."""
    from . import gitstate

    root = gitstate.repo_root(folder)
    if not root:
        return []
    fmt = ["--sort=-committerdate", "--format=%(refname:short)"]
    local = _git(root, "for-each-ref", *fmt, "refs/heads").split()
    remote = [r for r in _git(root, "for-each-ref", *fmt, "refs/remotes").split()
              if not r.endswith("/HEAD") and "/" in r and r.split("/", 1)[1] not in local]  # fmt: skip
    return local + remote


def create(folder: str, name: str, branch: str | None = None) -> str:
    """Make a worktree for a session named `name`, from the repo `folder` is in: on `branch` if
    given (a remote one, `origin/x`, gets a local `x` tracking it), else on a new branch named
    after the session from the current commit (or the existing branch of that name). Returns
    the folder to start the session in: the worktree, or the same subfolder in it."""
    import subprocess

    from . import gitstate

    root = gitstate.repo_root(folder)
    if not root:
        raise WorktreeError(f"{folder} isn't in a git repository")
    remotes = _git(root, "remote").split()
    is_remote = (
        bool(branch)
        and branch.split("/", 1)[0] in remotes
        and _git(root, "rev-parse", "--verify", "-q", f"refs/remotes/{branch}") != ""
    )
    local = branch.split("/", 1)[1] if is_remote else (branch or branch_name(name))
    path = worktree_path(root, branch_name(local))
    exists = _git(root, "rev-parse", "--verify", "-q", f"refs/heads/{local}") != ""
    if exists:
        args = ["worktree", "add", path, local]
    elif is_remote:
        args = ["worktree", "add", "--track", "-b", local, path, branch]
    else:
        args = ["worktree", "add", "-b", local, path]
    res = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True)
    if res.returncode != 0:
        raise WorktreeError(res.stderr.strip() or "git worktree add failed")
    sub = os.path.relpath(os.path.realpath(folder), os.path.realpath(root))
    inside = os.path.join(path, sub) if sub != "." else path
    return inside if os.path.isdir(inside) else path


@dataclass
class Worktree:
    path: str
    branch: str


def corral_worktrees(folder: str) -> list[Worktree]:
    """The worktrees corral made for this folder's repo (the ones in `<repo>.worktrees/`), by
    branch. Worktrees you made yourself are left out: cleaning up isn't corral's call there."""
    from . import gitstate

    root = gitstate.repo_root(folder)
    if not root:
        return []
    mine = os.path.realpath(worktree_path(root, "x")).rsplit(os.sep, 1)[0] + os.sep
    found, path = [], None
    for line in _git(root, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree ") :]
        elif line.startswith("branch ") and path and os.path.realpath(path).startswith(mine):
            found.append(Worktree(path, line[len("branch refs/heads/") :]))
    return sorted(found, key=lambda w: w.branch)


def why_keep(path: str, running: list[str]) -> str | None:
    """Why this worktree must stay, or None if it can go: a session runs in it (`running`: the
    sessions' folders), or it has uncommitted changes, new files included."""
    real = os.path.realpath(path)
    if any(os.path.realpath(r) == real or os.path.realpath(r).startswith(real + os.sep) for r in running):
        return "a session runs in it"
    changed = [line for line in _git(path, "status", "--porcelain").splitlines() if line.strip()]
    if changed:
        return f"uncommitted changes ({len(changed)} file{'s' * (len(changed) != 1)})"
    return None


def remove(path: str) -> None:
    """Remove a worktree's folder. Its branch, and everything committed on it, stays. Never
    forced: with uncommitted work it refuses (WorktreeError)."""
    import subprocess

    if why := why_keep(path, []):
        raise WorktreeError(f"kept: {why}")
    res = subprocess.run(["git", "-C", path, "worktree", "remove", path], capture_output=True, text=True)
    if res.returncode != 0:
        raise WorktreeError(res.stderr.strip() or "git worktree remove failed")
