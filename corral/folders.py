"""Folder paths for the new-session prompt: shell-like Tab completion and resolving.

Pure functions (plus `os` reads), so they can be tested without a terminal.
"""

import os


def expand(text: str, home: str) -> str:
    """What a typed path means: `~` is home, relative paths start from home."""
    text = text.strip()
    if text == "~" or text.startswith("~/"):
        text = home + text[1:]
    if not os.path.isabs(text):
        text = os.path.join(home, text)
    return os.path.normpath(text) if text else home


def complete(text: str, home: str) -> list[str]:
    """Folders that could finish `text`, spelled the way the user started typing
    (so `~/co` completes to `~/code/`, not `/Users/…/code/`). Each ends in `/`.

    Hidden folders are offered only when the typed name starts with a dot.
    """
    if text in ("~", ".", ".."):
        return [text + "/"]
    head, part = os.path.split(text)
    base = expand(head, home) if head else home
    try:
        names = sorted(e.name for e in os.scandir(base) if e.is_dir())
    except OSError:
        return []
    show_hidden = part.startswith(".")
    out = []
    for name in names:
        if not name.startswith(part) or (name.startswith(".") and not show_hidden):
            continue
        out.append(os.path.join(head, name) + "/" if head else name + "/")
    return out


def looks_like_path(text: str) -> bool:
    return text.startswith(("~", "/", "."))
