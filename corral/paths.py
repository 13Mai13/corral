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
CONFIG_DIR = Path(
    setting("CONFIG") or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "corral"
)
KEYS_FILE = CONFIG_DIR / "keys.toml"  # your own keys (see keys.load)
CONFIG_FILE = CONFIG_DIR / "config.toml"  # your settings (see config.load)

# Settings that didn't parse: (name, value, what was used instead). `corral doctor` shows them.
SETTING_ERRORS: list[tuple[str, str, str]] = []


def number_setting(name: str, default: str, kind: type = float):
    """A numeric setting; a value that doesn't parse falls back to the default (and is recorded)."""
    raw = setting(name, default)
    try:
        return kind(raw)
    except ValueError:
        SETTING_ERRORS.append((f"CORRAL_{name}", raw, default))
        return kind(default)


TMUX_SESSION = setting("SESSION", "corral")
DAILY_CAP = number_setting("CAP", "300")
SIDEBAR_WIDTH = number_setting("WIDTH", "34", int)
# Folders whose subfolders the new-session picker also lists, e.g. "~/code:~/work".
PROJECT_DIRS = [os.path.expanduser(p) for p in setting("PROJECT_DIRS").split(os.pathsep) if p.strip()]

TICK = number_setting("TICK", "1.0")  # seconds between the sidebar's looks (tests use less)
