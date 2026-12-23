"""Every test runs in a throwaway world: its own Claude config folder, corral state folder
and tmux server socket. Set here, before any corral module is imported, because
corral.paths reads these settings at import time. Nothing can touch the real setup."""

import os
import shutil
import tempfile
from pathlib import Path

import pytest

WORLD = Path(tempfile.mkdtemp(prefix="corral-tests-"))
CLAUDE_DIR = WORLD / "claude"
STATE_DIR = WORLD / "state"
TMUX_DIR = WORLD / "tmux"
BIN = WORLD / "bin"
for d in (CLAUDE_DIR / "sessions", CLAUDE_DIR / "projects", STATE_DIR, TMUX_DIR, BIN):
    d.mkdir(parents=True, exist_ok=True)

# The real Claude must never start inside tests: a stub that refuses comes first on PATH.
(BIN / "claude").write_text("#!/bin/sh\necho 'tests must not run the real claude' >&2\nexit 97\n")
(BIN / "claude").chmod(0o755)

os.environ.update(
    CLAUDE_CONFIG_DIR=str(CLAUDE_DIR),
    CORRAL_STATE=str(STATE_DIR),
    TMUX_TMPDIR=str(TMUX_DIR),
    CORRAL_NO_ADOPT="1",
    CORRAL_GH_POLL="0",
    PATH=f"{BIN}{os.pathsep}{os.environ.get('PATH', '')}",
    SHELL="/bin/sh",  # new sessions start through $SHELL -lc; keep the developer's shell config out
)
for key in ("TMUX", "TMUX_PANE", "CC_SIDEBAR_STATE", "CC_SIDEBAR_SESSION"):
    os.environ.pop(key, None)


def pytest_collection_modifyitems(config, items):
    if shutil.which("tmux"):
        return
    skip = pytest.mark.skip(reason="needs tmux")
    for item in items:
        if "integration" in item.keywords or "e2e" in item.keywords:
            item.add_marker(skip)


def pytest_sessionfinish(session, exitstatus):
    os.system("tmux kill-server >/dev/null 2>&1")
    shutil.rmtree(WORLD, ignore_errors=True)
