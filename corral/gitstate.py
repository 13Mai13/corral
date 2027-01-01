"""The git branch of a session's folder and whether it has uncommitted changes.

Asked of git at most every few seconds per folder (sessions in one folder share it), since
the sidebar redraws every second.
"""

import os
import re
import subprocess
import time
from dataclasses import dataclass

from . import paths

DEFAULT_BRANCHES = {"main", "master"}
CACHE_SECONDS = paths.number_setting("GIT_CACHE", "10")  # how long a folder's git state is reused


@dataclass(frozen=True)
class GitState:
    branch: str
    dirty: bool
    files: int = 0  # changed files, new ones included
    added: int = 0  # lines, in tracked files
    removed: int = 0


def parse_status(output: str) -> GitState:
    """From `git status --porcelain=v1 --branch`: the `## …` line, then one line per change."""
    lines = output.splitlines()
    head = lines[0][3:] if lines and lines[0].startswith("## ") else ""
    if head.startswith("HEAD (no branch)"):
        branch = "detached"
    elif head.startswith("No commits yet on "):
        branch = head[len("No commits yet on ") :]
    else:
        branch = re.split(r"\.\.\.| ", head, maxsplit=1)[0]
    changed = [line for line in lines[1:] if line.strip()]
    return GitState(branch, bool(changed), files=len(changed))


def parse_numstat(output: str) -> tuple[int, int]:
    """(lines added, lines removed) from `git diff --numstat` (binary files count no lines)."""
    added = removed = 0
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and parts[0].isdigit() and parts[1].isdigit():
            added, removed = added + int(parts[0]), removed + int(parts[1])
    return added, removed


def label(folder: str, state: GitState | None) -> str:
    """`shop:fix-login* 3f +40 −10`: the folder, the branch unless it's main/master, `*` and how
    much changed (files; lines added and removed) when there are uncommitted changes."""
    if state is None:
        return folder
    branch = "" if state.branch in DEFAULT_BRANCHES else f":{state.branch}"
    if not state.dirty:
        return f"{folder}{branch}"
    files = f" {state.files}f" if state.files else ""
    lines = f" +{state.added} −{state.removed}" if state.added or state.removed else ""
    return f"{folder}{branch}*{files}{lines}"


_cache: dict[str, tuple[float, GitState | None]] = {}


def cached(cwd: str) -> GitState | None:
    """What's known about the folder without asking git (None if never asked yet)."""
    hit = _cache.get(cwd)
    return hit[1] if hit else None


def stale(cwd: str, now: float | None = None) -> bool:
    hit = _cache.get(cwd)
    return not hit or (time.time() if now is None else now) - hit[0] >= CACHE_SECONDS


def git_state(cwd: str, now: float | None = None) -> GitState | None:
    """The folder's git state, or None if it isn't a git repo (cached per folder)."""
    now = time.time() if now is None else now
    hit = _cache.get(cwd)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        res = subprocess.run(
            ["git", "-C", cwd, "status", "--porcelain=v1", "--branch"],
            capture_output=True, text=True, timeout=5,
        )  # fmt: skip
        state = parse_status(res.stdout) if res.returncode == 0 else None
        if state and state.dirty:  # how much: lines changed in tracked files
            diff = subprocess.run(["git", "-C", cwd, "diff", "--numstat", "HEAD"],
                                  capture_output=True, text=True, timeout=5)  # fmt: skip
            added, removed = parse_numstat(diff.stdout) if diff.returncode == 0 else (0, 0)
            state = GitState(state.branch, True, state.files, added, removed)
    except (OSError, subprocess.TimeoutExpired):
        state = None
    _cache[cwd] = (now, state)
    if state is not None and cwd not in _roots:
        _roots[cwd] = repo_root(cwd)  # once per folder: a checkout's root doesn't move
    return state


_roots: dict[str, str | None] = {}  # folder → its checkout's root, filled by git_state


def cached_root(cwd: str) -> str | None:
    """The folder's checkout root, if the background refresh has looked it up (never runs git)."""
    return _roots.get(cwd)


def _git(cwd: str, *args: str) -> str | None:
    try:
        res = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return res.stdout if res.returncode == 0 else None


def repo_root(cwd: str) -> str | None:
    out = _git(cwd, "rev-parse", "--show-toplevel")
    return out.strip() if out else None


def _branch_base(root: str) -> str | None:
    """Where this branch left the default branch (None on the default branch itself)."""
    head = (_git(root, "rev-parse", "HEAD") or "").strip()
    default = (_git(root, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD") or "").strip()
    for candidate in filter(None, (default, "main", "master")):
        if _git(root, "rev-parse", "--verify", "-q", candidate) is None:
            continue
        base = (_git(root, "merge-base", "HEAD", candidate) or "").strip()
        return base if base and base != head else None
    return None


def changed_files(cwd: str) -> list[str]:
    """The files a session has changed, relative to its repo's root: what its branch changed
    since it left the default branch, plus uncommitted edits and new files. Not a repo: none."""
    root = repo_root(cwd)
    if not root:
        return []
    names: set[str] = set()
    if base := _branch_base(root):
        names.update((_git(root, "diff", "--name-only", base, "HEAD") or "").splitlines())
    names.update((_git(root, "diff", "--name-only", "HEAD") or "").splitlines())
    names.update((_git(root, "ls-files", "--others", "--exclude-standard") or "").splitlines())
    return sorted(n for n in names if n and os.path.isfile(os.path.join(root, n)))


def session_changes(cwd: str) -> tuple[str, list[tuple[str, int, int]], str] | None:
    """What a session changed: (title, [(path, added, removed)], diff). Its branch since it left
    the default branch, uncommitted edits, and new files. Only reads: git's index is untouched.
    None if the folder isn't in a git repo."""
    root = repo_root(cwd)
    if not root:
        return None
    branch = (_git(root, "branch", "--show-current") or "").strip() or "a detached HEAD"
    base = _branch_base(root)
    since = base or "HEAD"
    files = []
    for line in (_git(root, "diff", "--numstat", since) or "").splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            files.append(
                (
                    parts[2],
                    int(parts[0]) if parts[0].isdigit() else 0,
                    int(parts[1]) if parts[1].isdigit() else 0,
                )
            )
    diff = _git(root, "diff", since) or ""
    for name in (_git(root, "ls-files", "--others", "--exclude-standard") or "").splitlines():
        path = os.path.join(root, name)
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        files.append((name, len(lines), 0))
        diff += f"diff --git a/{name} b/{name}\nnew file\n--- /dev/null\n+++ b/{name}\n"
        diff += "".join(f"+{line}\n" for line in lines)
    what = f"changes on {branch}" + (" since it left the default branch" if base else ", uncommitted")
    return f"{os.path.basename(root)}: {what}", files, diff


def github_repo_from_url(url: str) -> str | None:
    """`owner/name` from a GitHub remote URL (SSH or HTTPS), or None for anything else."""
    m = re.match(r"^(?:git@github\.com:|ssh://git@github\.com/|https://github\.com/)([^/\s]+)/([^/\s]+?)(?:\.git)?/?$",
                 url.strip())  # fmt: skip
    return f"{m[1]}/{m[2]}" if m else None


_github_repos: dict[str, str | None] = {}  # checkout root → its GitHub repo (origin)


def github_repo(root: str) -> str | None:
    """The GitHub repo a checkout's `origin` points at (once per checkout; runs git)."""
    if root not in _github_repos:
        _github_repos[root] = github_repo_from_url(_git(root, "remote", "get-url", "origin") or "")
    return _github_repos[root]


def cached_github_repo(root: str) -> str | None:
    """github_repo's answer if it has been looked up (never runs git)."""
    return _github_repos.get(root)
