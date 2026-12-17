import os
from pathlib import Path

CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
SESSIONS_DIR = CLAUDE_DIR / "sessions"
PROJECTS_DIR = CLAUDE_DIR / "projects"
HISTORY_FILE = CLAUDE_DIR / "history.jsonl"


def setting(name: str, default: str = "") -> str:
    """CORRAL_<name>, or the pre-rename CC_SIDEBAR_<name>."""
    return os.environ.get(f"CORRAL_{name}") or os.environ.get(f"CC_SIDEBAR_{name}") or default


SETTING_PREFIXES = ("CORRAL_", "CC_SIDEBAR_")

STATE_DIR = Path(setting("STATE") or Path.home() / ".local/state/corral")
LEGACY_STATE_DIR = Path.home() / ".local/state/cc-sidebar"  # before the rename to corral
EVENTS_DIR = STATE_DIR / "events"
LEGACY_EVENTS_DIR = LEGACY_STATE_DIR / "events"  # where a not-yet-updated plugin still writes
UI_FILE = STATE_DIR / "ui.json"

TMUX_SESSION = setting("SESSION", "corral")
DAILY_CAP = float(setting("CAP", "300"))
SIDEBAR_WIDTH = int(setting("WIDTH", "34"))
# Folders whose subfolders the new-session picker also lists, e.g. "~/code:~/work".
PROJECT_DIRS = [os.path.expanduser(p) for p in setting("PROJECT_DIRS").split(os.pathsep) if p.strip()]
