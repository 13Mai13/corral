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
        "gh": {},  # GitHub notifications: items, opened, notified, checked_at
    }


def load() -> dict[str, Any]:
    try:
        data = json.loads(UI_FILE.read_text())
    except (OSError, ValueError):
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
