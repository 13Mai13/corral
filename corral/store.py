"""Small JSON state shared by the sidebar and corral-ctl (seen times, pending renames, ...)."""

import fcntl
import json
import os
import re
from collections.abc import Generator
from contextlib import contextmanager
from tempfile import NamedTemporaryFile
from typing import Any

from . import friendly
from .paths import STATE_DIR, UI_FILE

_last_read_error: tuple[type[OSError], str, str | None] | None = None


def _empty() -> dict[str, Any]:
    return {
        "seen": {},
        "renames": {},
        "to_agent": {},
        "guarded": {},  # repo → whether the TOAGENT: pre-commit hook went in (see review.guard)  # pane → a message waiting for that agent's prompt to be free
        "previous": None,
        "notified": {},
        "open": [],
        "last_open": [],
        "order": [],
        "branch_prs": {},  # "owner/repo@branch" → "#12 ❌", the PR of a session's branch
        "my_prs": {},  # your open PRs → "ci|review" at the last check (see mine.changes)
        "gh": {},  # GitHub notifications: items, opened, notified, checked_at
        "notes": {},  # session id -> a one-line note; #words in it are tags
        "pins": [],  # pinned session ids, in the order they were pinned
        "show": "all",  # status filter (Shift+F)
        "sort": "your order",  # sort mode (Shift+S)
        "compact": False,  # one line per session (d)
        "grouped": False,  # sidebar grouped by folder (G)
        "adopt": None,  # move in agents from detached tmux sessions: None until you answer
        "quiet_until": 0,  # do not disturb until this time (seconds); 0: off
        "held": [],  # notifications held back meanwhile (titles), summed up after
        "looked": {},  # the sidebar's last look: at, states (see App._announce)
        "width": None,  # sidebar width you chose (< > or a drag); None: the default
        "window_width": None,  # the window's width when corral last looked
        "collapsed": [],  # folder groups folded away
    }


def _keep_broken(raw: bytes) -> None:
    """Keep the five newest distinct damaged files, in publication order."""
    copies = sorted(
        (int(match[1] or 0), path)
        for path in STATE_DIR.glob("ui.json.broken*")
        if (match := re.fullmatch(r"ui\.json\.broken(?:\.([1-9][0-9]*))?", path.name))
        and not path.is_symlink()
        and path.is_file()
    )
    if any(path.read_bytes() == raw for _, path in copies):
        return
    name = f"ui.json.broken.{copies[-1][0] + 1}" if copies else "ui.json.broken"
    backup = STATE_DIR / name
    with NamedTemporaryFile(dir=STATE_DIR) as tmp:
        tmp.write(raw)
        tmp.flush()
        os.fsync(tmp.fileno())
        # Publish the finished copy without replacing another reader's backup.
        try:
            os.link(tmp.name, backup)
        except FileExistsError:
            if backup.is_symlink() or not backup.is_file() or backup.read_bytes() != raw:
                raise
    for _, path in copies[:-4]:
        path.unlink(missing_ok=True)


def _read() -> dict[str, Any]:
    try:
        raw = UI_FILE.read_bytes()
    except FileNotFoundError:
        return _empty()
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    base = _empty()
    if isinstance(data, dict):
        base.update(data)
        if "adopt" not in data:  # from before corral asked: it always moved them in, so keep that
            base["adopt"] = True
    else:
        _keep_broken(raw)
    return base


def load() -> dict[str, Any]:
    """The sidebar can still display defaults if reading or backing up fails."""
    global _last_read_error
    try:
        data = _read()
    except OSError as error:
        # A failed link has a different temporary source on every sidebar tick.
        target = error.filename2 or error.filename
        failure = (type(error), error.strerror or str(error), target)
        if failure != _last_read_error:
            _last_read_error = failure
            friendly.log_crash(error, "reading or backing up ui.json")
        return _empty()
    _last_read_error = None
    return data


@contextmanager
def update() -> Generator[dict[str, Any]]:
    """Read-modify-write ui.json under an exclusive lock."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with open(STATE_DIR / "ui.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = load()
        yield data
        if UI_FILE.is_dir():  # load() already logged it, and a file cannot replace a directory.
            return
        tmp = UI_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        os.replace(tmp, UI_FILE)
