"""How the sidebar lays out sessions: a flat list, or grouped by folder with collapsible groups.

Pure: the sidebar draws whatever rows this returns, and the cursor moves over them.
"""

import os
import re
from collections.abc import Callable
from dataclasses import dataclass


@dataclass
class Item:
    """A session row. `number` is its place in the session order (Alt+N, goto N)."""

    session: object
    number: int


@dataclass
class Group:
    """A folder header: how many sessions it has and how many need you."""

    name: str
    count: int
    needs_you: int
    collapsed: bool


PINNED = "📌 pinned"


def tags(note: str) -> list[str]:
    """The #words in a session's note, lower-cased: '#blocked #Q4' → ['blocked', 'q4'].
    A '#' followed only by digits is an issue number, not a tag."""
    return [t.lower() for t in re.findall(r"(?<![\w#])#([A-Za-z][\w-]*)", note or "")]


def group_of(session) -> str:
    if getattr(session, "pinned", False):
        return PINNED
    return os.path.basename(session.cwd.rstrip("/")) or session.cwd


# Status filters (Shift+F cycles through them). "idle" covers idle and done.
SHOWS = ["all", "needs you", "working", "idle"]


def shown(session, show: str) -> bool:
    state = getattr(session, "state", "")
    return {
        "all": True,
        "needs you": state in ("permission", "waiting"),
        "working": state == "working",
        "idle": state in ("idle", "waiting"),
    }.get(show, True)


# Sort modes (Shift+S cycles through them). "your order" is the arranged order (Shift+J/K).
SORTS = ["your order", "needs you", "recent", "spend"]
URGENCY = {"permission": 0, "waiting": 1, "working": 2, "idle": 3}


def queue_key(s) -> tuple:
    """The attention queue: everyone who needs you, longest waiting first (asking or done
    alike), then working, then idle."""
    if s.needs_you:
        return (0, float(getattr(s, "state_since", 0) or 0))
    return (URGENCY.get(getattr(s, "state", ""), 4), 0.0)


def sort_key(mode: str, costs: dict[str, float]) -> Callable | None:
    """A key for `layout`'s sort, or None for your own order. Pinned sessions always stay on
    top; ties keep your order (the sort is stable)."""
    if mode == "needs you":
        return lambda s: (not s.pinned, *queue_key(s))
    if mode == "recent":
        return lambda s: (not s.pinned, -float(getattr(s, "last_active", 0) or 0))
    if mode == "spend":
        return lambda s: (not s.pinned, -costs.get(getattr(s, "session_id", ""), 0.0))
    return None


def layout(
    sessions: list, grouped: bool, collapsed: set[str], show: str = "all", sort: Callable | None = None
) -> list[Item | Group]:
    """Rows to draw. Numbers are each session's place in the whole order, so a filter, a
    sort or a group never changes what Alt+N means."""
    items = [Item(s, n) for n, s in enumerate(sessions, 1) if shown(s, show)]
    if sort:
        items.sort(key=lambda item: sort(item.session))
    if not grouped:
        return list(items)
    groups: dict[str, list[Item]] = {}
    for item in items:  # groups in the order their first session appears
        groups.setdefault(group_of(item.session), []).append(item)
    rows: list[Item | Group] = []
    for name, members in groups.items():
        folded = name in collapsed
        rows.append(Group(name, len(members), sum(1 for m in members if m.session.needs_you), folded))
        if not folded:
            rows.extend(members)
    return rows
