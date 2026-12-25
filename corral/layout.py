"""How the sidebar lays out sessions: a flat list, or grouped by folder with collapsible groups.

Pure: the sidebar draws whatever rows this returns, and the cursor moves over them.
"""

import os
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


def layout(sessions: list, grouped: bool, collapsed: set[str], show: str = "all") -> list[Item | Group]:
    """Rows to draw. Numbers are each session's place in the whole order, so a filter or a
    group never changes what Alt+N means."""
    items = [Item(s, n) for n, s in enumerate(sessions, 1) if shown(s, show)]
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
