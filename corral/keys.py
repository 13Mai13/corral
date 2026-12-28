"""Sidebar keys, laid out for a small split keyboard (Corne-style, 42 keys).

Every action is one press on the base layer: home row, thumbs (Space / Enter) and
a few letters. No counts, no chords, no number row, no F-keys. Arrows also work
for when they're on a layer you're already holding.

Pure logic, no Textual, so it can be tested on its own.
"""

from dataclasses import dataclass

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
    "u": "recover",
    "g": "github",
    "v": "preview",
    "G": "group",
    "s": "pin",
    "F": "filter",
    "S": "sort",
    "R": "restart",
    "c": "clone",
    "m": "mark",
    "t": "note",
    ">": "wider",
    "<": "narrower",
    ";": "palette",
    "/": "search",
    "?": "help",
    "escape": "cancel",
}


def action_for(key: str) -> str | None:
    return KEYMAP.get(key)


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
    "wider": "Wider sidebar",
    "narrower": "Narrower sidebar",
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


def palette_entries() -> list[Entry]:
    """One entry per action, with its simplest key (a single letter beats arrows)."""
    keys_for: dict[str, list[str]] = {}
    for key, action in KEYMAP.items():
        keys_for.setdefault(action, []).append(key)
    entries = []
    for action, ks in keys_for.items():
        if action in NOT_IN_PALETTE:
            continue
        best = min(ks, key=lambda k: (len(k) > 1 and k not in ("space", "tab"), len(k)))
        entries.append(Entry(action, TITLES[action], key_label(best)))
    return sorted(entries, key=lambda e: e.title)
