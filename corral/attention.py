"""What deserves a desktop notification. Pure: compares the states corral saw last time
with the states now, so each event is announced once, at the moment it happens."""

from .sessions import PERMISSION, WAITING, WORKING


def to_notify(before: dict[str, str], sessions, stage: str | None) -> list[tuple[str, str]]:
    """(title, text, pane) for each session that just changed in a way you'd want to hear about.

    `before` maps session id → state at the last look; sessions not in it are new (nothing
    to announce). The session on stage (`stage`, a pane id) is the one you're watching."""
    out = []
    for s in sessions:
        was = before.get(s.session_id)
        if was is None or s.pane_id == stage:
            continue
        if was == WORKING and s.state == WAITING:
            out.append((f"✅ {s.display_name} finished", "ready for you", s.pane_id))
        elif s.state == PERMISSION and was != PERMISSION:
            out.append(
                (f"🔴 {s.display_name} needs you", s.asking or "it's asking for permission", s.pane_id)
            )
    return out
