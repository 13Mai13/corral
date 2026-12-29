"""Debug log: with CORRAL_DEBUG=1, one JSON line per event in debug.jsonl in the state
folder (every tmux command and its result, every session file skipped and why), so
discovery and pane-management problems can be diagnosed. Local only; capped in size."""

import json
import os
import sys
import time
from pathlib import Path

from . import paths

MAX_BYTES = 5 * 1024 * 1024  # then it becomes debug.jsonl.1 (one older copy) and starts over


def enabled() -> bool:
    return paths.setting("DEBUG") not in ("", "0")


def log(what: str, file: Path | None = None, **fields) -> None:
    """Record one event. Never raises: a debug log must not break corral."""
    if not enabled():
        return
    path = file or paths.STATE_DIR / "debug.jsonl"
    entry = {
        "ts": round(time.time(), 3),
        "proc": os.path.basename(sys.argv[0] or "?"),
        "what": what,
        **fields,
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > MAX_BYTES:
            path.replace(path.with_name(path.name + ".1"))
        with path.open("a") as f:
            f.write(json.dumps(entry, default=str) + "\n")
    except OSError:
        pass
