"""Sidebar keys, laid out for a small split keyboard (Corne-style, 42 keys).

Every action is one press on the base layer: home row, thumbs (Space / Enter) and
a few letters. No counts, no chords, no number row, no F-keys. Arrows also work
for when they're on a layer you're already holding.

Pure logic, no Textual, so it can be tested on its own. Your own keys come from
keys.toml (see `load`).
"""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import paths

# Key (as Textual names it, or the printable character) → action.
KEYMAP: dict[str, str] = {
    "j": "down",
    "down": "down",
    "ctrl+n": "down",
    "k": "up",
    "up": "up",
    "ctrl+p": "up",
    "J": "move_down",
    "shift+down": "move_down",
    "K": "move_up",
    "shift+up": "move_up",
    "space": "open",
    " ": "open",
    "enter": "open",
    "f": "open_full",
    "tab": "next_waiting",
    "shift+tab": "prev_waiting",
    "b": "back",
    "n": "new",
    "r": "rename",
    "x": "kill",
    "Q": "quit",
    "u": "recover",
    "g": "github",
    "p": "my_prs",
    "i": "issues",
    "v": "preview",
    "e": "changes",
    "W": "worktrees",
    "G": "group",
    "s": "pin",
    "F": "filter",
    "S": "sort",
    "R": "restart",
    "c": "clone",
    "m": "mark",
    "t": "note",
    "a": "review",
    "D": "quiet",
    ">": "wider",
    "<": "narrower",
    "d": "density",
    ";": "palette",
    "/": "search",
    "?": "help",
    "escape": "cancel",
}


# The global keys (tmux key names) → action. They work anywhere in the corral session.
GLOBAL_KEYS: dict[str, str] = {
    "M-Space": "toggle",
    "M-Tab": "next-waiting",
    "M-.": "next",
    "M-,": "previous",
    "M-z": "zoom",
    "M-u": "sessions",
    "M-g": "github",
}


def action_for(key: str, keymap: dict[str, str] | None = None) -> str | None:
    return (KEYMAP if keymap is None else keymap).get(key)


@dataclass
class Keys:
    sidebar: dict[str, str] = field(default_factory=lambda: dict(KEYMAP))
    globals: dict[str, str] = field(default_factory=lambda: dict(GLOBAL_KEYS))
    problems: list[str] = field(default_factory=list)


def _apply(where: str, keymap: dict[str, str], wanted: object, problems: list[str]) -> None:
    """Give each action in `wanted` (action → key or list of keys) those keys instead of
    its own. A key another action had moves over, and that's reported."""
    if not isinstance(wanted, dict):
        problems.append(f"[{where}] should be a table of action = key")
        return
    actions = set(keymap.values())
    for action, value in wanted.items():
        if action not in actions:
            problems.append(f"{where}: no action called {action}")
            continue
        new = [value] if isinstance(value, str) else value
        if not isinstance(new, list) or not new or not all(isinstance(k, str) and k for k in new):
            problems.append(f"{where}: {action} should be a key or a list of keys")
            continue
        for key in [k for k, a in keymap.items() if a == action]:
            del keymap[key]
        for key in new:
            if keymap.get(key, action) != action:
                problems.append(f"{where}: {key} was {keymap[key]}, now {action}")
            keymap[key] = action


def load(path: Path | None = None) -> Keys:
    """The keys to use: the defaults, changed by keys.toml if there is one.

        [sidebar]
        pin = "w"                 # one key
        kill = ["X", "delete"]    # or several

        [global]                  # tmux key names
        zoom = "M-m"

    Never fails: anything it can't use is skipped and listed in `problems`."""
    keys = Keys()
    try:
        data = tomllib.loads((path or paths.KEYS_FILE).read_text())
    except FileNotFoundError:
        return keys
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        keys.problems.append(f"keys.toml doesn't parse: {e}")
        return keys
    for table, wanted in data.items():
        if table == "sidebar":
            _apply("sidebar", keys.sidebar, wanted, keys.problems)
        elif table == "global":
            _apply("global", keys.globals, wanted, keys.problems)
        else:
            keys.problems.append(f"unknown table [{table}] (use [sidebar] or [global])")
    return keys


def matches(pattern: str, *fields: str) -> bool:
    """Smartcase: case-insensitive unless the pattern has a capital."""
    if not pattern:
        return False
    if pattern != pattern.lower():
        return any(pattern in f for f in fields)
    return any(pattern in f.lower() for f in fields)


# ---- the command palette (; or Ctrl+P) ----------------------------------------------------

# What each action is called in the palette. Every action in KEYMAP needs a title here,
# except the ones that aren't commands (moving the cursor, Esc).
TITLES = {
    "open": "Open on the stage",
    "open_full": "Open full screen",
    "next_waiting": "Next session that needs you",
    "prev_waiting": "Previous session that needs you",
    "back": "Back to the previous session",
    "new": "New session",
    "rename": "Rename",
    "kill": "Close (u brings it back)",
    "recover": "All sessions: open or resume one",
    "search": "Find a session",
    "help": "All keys",
    "github": "GitHub: reviews, comments, mentions",
    "preview": "Preview without switching",
    "group": "Group by folder on/off",
    "pin": "Pin to the top / unpin",
    "filter": "Filter: needs you, working, idle",
    "sort": "Sort: needs you, recent, spend",
    "restart": "Restart (same conversation)",
    "clone": "Clone: new agent, same folder",
    "mark": "Mark (close / restart all marked)",
    "note": "Note and #tags",
    "changes": "What it changed (diff)",
    "worktrees": "Worktrees: remove finished ones",
    "my_prs": "My open PRs: CI, reviews",
    "issues": "Start an agent on one of my issues",
    "review": "Send TOAGENT: comments to the agent",
    "quit": "Stop corral (agents keep running)",
    "quiet": "Do not disturb for an hour / end it",
    "wider": "Wider sidebar",
    "narrower": "Narrower sidebar",
    "density": "Compact / expanded rows",
    "move_down": "Move session down",
    "move_up": "Move session up",
}
NOT_IN_PALETTE = {"down", "up", "cancel", "palette"}


@dataclass(frozen=True)
class Entry:
    action: str
    title: str
    key: str  # how to press it, e.g. "s", "Space", "Shift+Tab"


def key_label(key: str) -> str:
    named = {"space": "Space", "enter": "Enter", "tab": "Tab", "escape": "Esc"}
    if key in named:
        return named[key]
    if key.startswith("shift+"):
        return "Shift+" + key_label(key[len("shift+") :]).capitalize()
    if len(key) == 1 and key.isupper():
        return f"Shift+{key.lower()}"
    return key


def palette_entries(keymap: dict[str, str] | None = None) -> list[Entry]:
    """One entry per action, with its simplest key (a single letter beats arrows)."""
    keys_for: dict[str, list[str]] = {}
    for key, action in (KEYMAP if keymap is None else keymap).items():
        keys_for.setdefault(action, []).append(key)
    entries = []
    for action, ks in keys_for.items():
        if action in NOT_IN_PALETTE:
            continue
        best = min(ks, key=lambda k: (len(k) > 1 and k not in ("space", "tab"), len(k)))
        entries.append(Entry(action, TITLES[action], key_label(best)))
    return sorted(entries, key=lambda e: e.title)
