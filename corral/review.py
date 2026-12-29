"""Review comments for the agent, written in the code: a comment holding the marker
(`# TOAGENT: use a dataclass here`) on the line or block you want changed. corral finds them
in a session's changed files and, when you ask, hands them to that session's agent.
Finding and wording them is pure; `scan` reads the files (call it off the UI thread)."""

import os
import re
from dataclasses import dataclass, field

MARKER = "TOAGENT:"
COMMENT = r"(?:#|//|--|/\*|<!--|;|%)"  # what a comment starts with, in most languages
BLOCK_LINES = 8  # at most this much of the code under a comment goes with it


@dataclass
class Comment:
    path: str
    line: int  # 1-based, the comment's own line
    text: str  # what you asked for
    block: list[str] = field(default_factory=list)  # the code it sits on


def find_comments(files: dict[str, str], marker: str = MARKER) -> list[Comment]:
    """Every marked comment in these files (path → text), in order."""
    pattern = re.compile(COMMENT + r"\s*" + re.escape(marker) + r"\s*(.*?)\s*(?:\*/|-->)?\s*$")
    found = []
    for path, text in files.items():
        lines = text.splitlines()
        for i, line in enumerate(lines):
            m = pattern.search(line)
            if not m:
                continue
            block = []
            for below in lines[i + 1 : i + 1 + BLOCK_LINES]:
                if not below.strip():
                    break
                block.append(below)
            found.append(Comment(path, i + 1, m[1], block))
    return found


def message(comments: list[Comment], marker: str = MARKER) -> str:
    """What the agent gets: each comment with its place and code, and what to do with it."""
    parts = [f"Review comments on your changes ({len(comments)}). Make each change asked for:", ""]
    for n, c in enumerate(comments, 1):
        parts.append(f"{n}. {c.path}:{c.line}: {c.text}")
        parts.extend(f"   {line}" for line in c.block)
    parts += [
        "",
        f"When a comment is done, delete its `{marker}` comment line. Leave any you disagree with, and say why.",
        f"These `{marker}` lines must never be committed: remove them before any commit.",
    ]
    return "\n".join(parts)


MAX_FILE = 512 * 1024  # bigger files (generated, data) aren't read
_found: dict[str, list[Comment]] = {}  # folder → its comments at the last scan


def scan(cwd: str, marker: str = MARKER) -> list[Comment]:
    """The marked comments in the files this folder's session changed (see
    gitstate.changed_files). Remembered for `cached`."""
    from . import gitstate

    root = gitstate.repo_root(cwd)
    files = {}
    for name in gitstate.changed_files(cwd) if root else []:
        path = os.path.join(root, name)
        try:
            if os.path.getsize(path) <= MAX_FILE:
                with open(path, encoding="utf-8") as f:
                    files[name] = f.read()
        except (OSError, UnicodeDecodeError):
            continue  # gone meanwhile, or not text
    found = find_comments(files, marker)
    _found[cwd] = found
    if found:
        guard(root, marker)
    return found


def guard(root: str, marker: str = MARKER) -> None:
    """The first time a repo has review comments, put the git pre-commit check in it, and
    remember the outcome (corral doctor shows it; corral uninstall takes the hooks out)."""
    from . import store

    if root in (store.load().get("guarded") or {}):
        return
    outcome = install_git_guard(root, marker)
    with store.update() as ui:
        ui.setdefault("guarded", {})[root] = outcome


def cached(cwd: str) -> list[Comment]:
    return _found.get(cwd, [])


def remember_marker(marker: str) -> None:
    """Keep the marker where the plugin's commit guard (plugin/hooks/guard.sh) and the git
    pre-commit hook read it, so they block yours, not just the default."""
    from . import paths

    try:
        paths.STATE_DIR.mkdir(parents=True, exist_ok=True)
        (paths.STATE_DIR / "review-marker").write_text(marker + "\n")
    except OSError:
        pass


# ---- the git pre-commit hook: nobody commits a review comment ------------------------
#
# Self-contained on purpose: no path to corral in it, so uninstalling corral (or moving it)
# can never leave a hook that breaks your commits. It reads the marker corral remembers.

GIT_HOOK_TAG = "# corral-review-guard"
GIT_HOOK = (
    """#!/bin/sh
# corral: {marker_hint} review comments must never be committed. Added by corral;
# `corral uninstall` removes it and puts back any hook that was here before.
"""
    + GIT_HOOK_TAG
    + r"""
state="${CORRAL_STATE:-$HOME/.local/state/corral}"
marker=$(head -n 1 "$state/review-marker" 2>/dev/null)
[ -n "$marker" ] || marker="TOAGENT:"
found=$(git diff --cached -U0 --no-color 2>/dev/null |
  awk -v m="$marker" '/^\+\+\+ /{f=substr($0,7); next} /^\+/ && index($0,m){print "  " f ": " substr($0,2)}')
if [ -n "$found" ]; then
  echo "corral: not committing: these $marker review comments must never be committed:" >&2
  echo "$found" >&2
  echo "Remove them (or unstage them), then commit." >&2
  exit 1
fi
before="$(dirname "$0")/pre-commit.before-corral"
[ -x "$before" ] && exec "$before" "$@"
exit 0
"""
)


def _git_out(cwd: str, *args: str) -> str | None:
    import subprocess

    try:
        res = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return res.stdout.strip() if res.returncode == 0 else None


def _hooks_dir(cwd: str) -> tuple[str | None, str]:
    """(where this repo's pre-commit hook goes, or None) and why not."""
    if _git_out(cwd, "rev-parse", "--git-dir") is None:
        return None, "not a git repo"
    custom = _git_out(cwd, "config", "core.hooksPath")
    if custom:  # husky, pre-commit…: that folder is usually committed with the repo
        return None, f"not installed: this repo's hooks are in {custom} (core.hooksPath)"
    hooks = _git_out(cwd, "rev-parse", "--path-format=absolute", "--git-path", "hooks")
    return (hooks, "") if hooks else (None, "not a git repo")


def install_git_guard(cwd: str, marker: str = MARKER) -> str:
    """Put corral's pre-commit check in this repo: "installed", "already", or why not. A hook
    that was already there is kept as pre-commit.before-corral and still runs after it."""
    hooks, why = _hooks_dir(cwd)
    if not hooks:
        return why
    hook = os.path.join(hooks, "pre-commit")
    try:
        if os.path.exists(hook):
            with open(hook) as f:
                if GIT_HOOK_TAG in f.read():
                    return "already"
            os.replace(hook, hook + ".before-corral")
        os.makedirs(hooks, exist_ok=True)
        with open(hook, "w") as f:
            f.write(GIT_HOOK.replace("{marker_hint}", marker))
        os.chmod(hook, 0o755)
    except OSError as e:
        return f"not installed: {e}"
    return "installed"


def remove_git_guard(cwd: str) -> None:
    """Take corral's check out of this repo, and put back the hook that was there before."""
    hooks, _ = _hooks_dir(cwd)
    if not hooks:
        return
    hook = os.path.join(hooks, "pre-commit")
    try:
        with open(hook) as f:
            if GIT_HOOK_TAG not in f.read():
                return  # not corral's
        os.remove(hook)
        if os.path.exists(hook + ".before-corral"):
            os.replace(hook + ".before-corral", hook)
    except OSError:
        pass
