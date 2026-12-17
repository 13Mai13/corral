import os
from pathlib import Path

CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
SESSIONS_DIR = CLAUDE_DIR / "sessions"
PROJECTS_DIR = CLAUDE_DIR / "projects"
HISTORY_FILE = CLAUDE_DIR / "history.jsonl"

STATE_DIR = Path(os.environ.get("CC_SIDEBAR_STATE", Path.home() / ".local/state/cc-sidebar"))
EVENTS_DIR = STATE_DIR / "events"
UI_FILE = STATE_DIR / "ui.json"

TMUX_SESSION = os.environ.get("CC_SIDEBAR_SESSION", "cc")
DAILY_CAP = float(os.environ.get("CC_SIDEBAR_CAP", "300"))
SIDEBAR_WIDTH = int(os.environ.get("CC_SIDEBAR_WIDTH", "34"))
# Folders whose subfolders the new-session picker also lists, e.g. "~/code:~/work".
PROJECT_DIRS = [
    os.path.expanduser(p)
    for p in os.environ.get("CC_SIDEBAR_PROJECT_DIRS", "").split(os.pathsep)
    if p.strip()
]
