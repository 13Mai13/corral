"""What deserves a desktop notification. Pure: compares the states corral saw last time
with the states now, so each event is announced once, at the moment it happens."""

from .config import Notifications
from .sessions import PERMISSION, WAITING, WORKING

STUCK = "stuck"  # a state of its own here, so "may be stuck" is announced once


def state_key(s) -> str:
    """What to remember about a session between looks."""
    return STUCK if getattr(s, "stuck", False) else s.state


def to_notify(
    before: dict[str, str],
    sessions,
    stage: str | None,
    policy: Notifications | None = None,
    announced: dict[str, str] | None = None,
) -> list[tuple[str, str, str]]:
    """(title, text, pane) for each session that just changed in a way you'd want to hear about.

    `before` maps session id → state at the last look; sessions not in it are new (nothing
    to announce). The session on stage (`stage`, a pane id) is the one you're watching.
    `policy` (config.toml) turns events off and mutes folders. `announced` (session id →
    the last event announced, updated here) makes sure one event never notifies twice, even
    if its state flickers."""
    policy = policy or Notifications()
    announced = {} if announced is None else announced
    out = []
    for s in sessions:
        was = before.get(s.session_id)
        if was is None or s.pane_id == stage or policy.muted(s.cwd):
            continue
        if was in (WORKING, STUCK) and s.state == WAITING and policy.finished:
            event = (f"done@{s.status_updated_at:.0f}", f"✅ {s.display_name} finished", "ready for you")
        elif s.state == PERMISSION and was != PERMISSION and policy.permission:
            asked = s.asking or "it's asking for permission"
            event = (f"asks@{s.asked_at:.0f}", f"🔴 {s.display_name} needs you", asked)
        elif state_key(s) == STUCK and was != STUCK and policy.stuck:
            event = (
                f"stuck@{s.last_active:.0f}",
                f"🟠 {s.display_name} may be stuck",
                "no activity for a while",
            )
        else:
            continue
        key, title, text = event
        if announced.get(s.session_id) != key:
            announced[s.session_id] = key
            out.append((title, text, s.pane_id))
    return out


Notification = tuple[str, str, str | None]  # title, text, pane to open on a click


def hold_or_send(
    events: list[Notification], now: float, quiet_until: float, held: list[str]
) -> tuple[list[Notification], list[str]]:
    """Do not disturb: until `quiet_until`, hold events (their titles) instead of sending
    them; once it's over, one summary of what was held. Returns (to send, still held)."""
    if now < quiet_until:
        return [], held + [title for title, _, _ in events]
    if not held:
        return events, []
    shown = " · ".join(held[:3]) + (f" · and {len(held) - 3} more" if len(held) > 3 else "")
    return [("🔕 While you were away", shown, None), *events], []


def short_status(sessions) -> str:
    """`🔴1 🟡2 🟢3`: asking, done and waiting for you, working (🟠 may be stuck). Empty
    when there's nothing to say. For a tmux status line (corral-ctl status --short)."""
    counts = {"🔴": 0, "🟡": 0, "🟠": 0, "🟢": 0}
    for s in sessions:
        if s.state == PERMISSION:
            counts["🔴"] += 1
        elif s.state == WAITING:
            counts["🟡"] += 1
        elif state_key(s) == STUCK:
            counts["🟠"] += 1
        elif s.state == WORKING:
            counts["🟢"] += 1
    return " ".join(f"{icon}{n}" for icon, n in counts.items() if n)


def degraded_line(problems: list[str], silent: int) -> str:
    """One header line when the status can't be trusted: a known setup problem first, else
    how many working sessions aren't reporting (started before the plugin, or hooks broken)."""
    if problems:
        return f"⚠ no 'asks' status: {problems[0]}\n  run corral doctor"
    if silent:
        return f"⚠ {silent} not reporting status\n  run corral doctor"
    return ""


SILENT_AFTER = 5  # seconds working without any hook event before it counts


def not_reporting(sessions, now: float) -> list:
    """Sessions working for a while that never sent a hook event: their hooks aren't
    running, so corral can't see them ask permission."""
    return [
        s for s in sessions if s.state == WORKING and not s.reporting and now - s.state_since >= SILENT_AFTER
    ]
