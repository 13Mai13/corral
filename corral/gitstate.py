"""The git branch of a session's folder and whether it has uncommitted changes.

Asked of git at most every few seconds per folder (sessions in one folder share it), since
the sidebar redraws every second.
"""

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
    return GitState(branch, any(line.strip() for line in lines[1:]))


def label(folder: str, state: GitState | None) -> str:
    """`shop:fix-login*`: the folder, the branch unless it's main/master, `*` for changes."""
    if state is None:
        return folder
    branch = "" if state.branch in DEFAULT_BRANCHES else f":{state.branch}"
    return f"{folder}{branch}{'*' if state.dirty else ''}"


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
    except (OSError, subprocess.TimeoutExpired):
        state = None
    _cache[cwd] = (now, state)
    return state
