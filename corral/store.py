"""Small JSON state shared by the sidebar and corral-ctl (seen times, pending renames, ...)."""

import fcntl
import json
import os
from collections.abc import Generator
from contextlib import contextmanager, suppress
from itertools import count
from tempfile import NamedTemporaryFile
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


def _keep_broken(raw: bytes) -> None:
    """Keep one complete copy of each damaged state file, even if two readers race."""
    for n in count():
        backup = UI_FILE.with_name("ui.json.broken" + (f".{n}" if n else ""))
        if not backup.exists():
            with NamedTemporaryFile(dir=STATE_DIR) as tmp:
                tmp.write(raw)
                tmp.flush()
                os.fsync(tmp.fileno())
                # Publish the finished copy without replacing another reader's backup.
                with suppress(FileExistsError):
                    os.link(tmp.name, backup)
        if backup.read_bytes() == raw:
            return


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
    else:
        _keep_broken(raw)
    return base


def load() -> dict[str, Any]:
    """The sidebar can still display defaults if reading or backing up fails."""
    try:
        return _read()
    except OSError:
        return _empty()


@contextmanager
def update() -> Generator[dict[str, Any]]:
    """Read-modify-write ui.json under an exclusive lock."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with open(STATE_DIR / "ui.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = _read()  # A read or backup failure must stop the write.
        yield data
        tmp = UI_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        os.replace(tmp, UI_FILE)
