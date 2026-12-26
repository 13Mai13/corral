"""Small JSON state shared by the sidebar and corral-ctl (seen times, pending renames, ...)."""

import fcntl
import json
import os
from collections.abc import Generator
from contextlib import contextmanager
from typing import Any

from .paths import STATE_DIR, UI_FILE


def _empty() -> dict[str, Any]:
    return {
        "seen": {},
        "renames": {},
        "previous": None,
        "notified": {},
        "open": [],
        "last_open": [],
        "order": [],
        "gh": {},
        "pins": [],  # pinned session ids, in the order they were pinned
        "show": "all",  # status filter (Shift+F)
        "sort": "your order",  # sort mode (Shift+S)
        "grouped": False,  # sidebar grouped by folder (G)
        "collapsed": [],  # folder groups folded away  # GitHub notifications: items, opened, notified, checked_at
    }


def _keep_broken(text: str) -> None:
    """A state file that isn't valid JSON gets replaced on the next save; keep a copy first
    (once per broken content) so nothing is lost silently."""
    backup = UI_FILE.with_name("ui.json.broken")
    try:
        if not backup.exists() or backup.read_text() != text:
            backup.write_text(text)
    except OSError:
        pass


def load() -> dict[str, Any]:
    try:
        text = UI_FILE.read_text()
    except OSError:
        return _empty()
    try:
        data = json.loads(text)
    except ValueError:
        _keep_broken(text)
        return _empty()
    base = _empty()
    base.update(data if isinstance(data, dict) else {})
    return base


@contextmanager
def update() -> Generator[dict[str, Any]]:
    """Read-modify-write ui.json under an exclusive lock."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with open(STATE_DIR / "ui.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = load()
        yield data
        tmp = UI_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        os.replace(tmp, UI_FILE)
