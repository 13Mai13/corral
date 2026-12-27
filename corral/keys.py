"""Sidebar keys, laid out for a small split keyboard (Corne-style, 42 keys).

Every action is one press on the base layer: home row, thumbs (Space / Enter) and
a few letters. No counts, no chords, no number row, no F-keys. Arrows also work
for when they're on a layer you're already holding.

Pure logic, no Textual, so it can be tested on its own.
"""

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
