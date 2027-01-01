"""Your settings in config.toml (keys live in keys.toml). Never fails: what it can't use is
skipped, listed in `problems`, and shown by `corral doctor`.

    [notifications]
    finished = true          # an agent in the background finished
    permission = true        # an agent in the background asks for permission
    github = true            # new GitHub activity
    spend = true             # the daily spend reached 80% / 95% of the cap
    stuck = true             # an agent may be stuck (see [agents])
    sound = "Submarine"      # a macOS sound name; "" for silent
    mute = ["~/scratch"]     # agents in these folders (and below) never notify

    [agents]
    stuck_after = 10         # minutes working with no activity before "may be stuck"; 0: off

    [review]
    marker = "TOAGENT:"      # in a code comment: a review comment for the session's agent
"""

import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from . import paths


@dataclass
class Notifications:
    finished: bool = True
    permission: bool = True
    github: bool = True
    spend: bool = True
    stuck: bool = True
    sound: str = "Submarine"
    mute: list[str] = field(default_factory=list)

    def muted(self, folder: str) -> bool:
        return any(folder == m or folder.startswith(m + os.sep) for m in self.mute)


@dataclass
class Agents:
    stuck_after: float = 10  # minutes working with no activity before "may be stuck"; 0: off


@dataclass
class Review:
    marker: str = "TOAGENT:"  # in a code comment: a review comment for the session's agent


@dataclass
class Cost:
    show: str = "dollars"  # dollars (an estimate at API prices), tokens, or none


@dataclass
class Config:
    notifications: Notifications = field(default_factory=Notifications)
    agents: Agents = field(default_factory=Agents)
    review: Review = field(default_factory=Review)
    cost: Cost = field(default_factory=Cost)
    problems: list[str] = field(default_factory=list)


def _notifications(table: object, problems: list[str]) -> Notifications:
    n = Notifications()
    if not isinstance(table, dict):
        problems.append("[notifications] should be a table")
        return n
    known = {f.name for f in fields(n)}
    for name, value in table.items():
        if name not in known:
            problems.append(f"notifications: no setting called {name}")
        elif name == "mute":
            if isinstance(value, list) and all(isinstance(v, str) for v in value):
                n.mute = [os.path.expanduser(v).rstrip(os.sep) or os.sep for v in value]
            else:
                problems.append("notifications.mute should be a list of folders")
        elif name == "sound":
            if isinstance(value, str):
                n.sound = value
            else:
                problems.append('notifications.sound should be a sound name, or "" for none')
        elif isinstance(value, bool):
            setattr(n, name, value)
        else:
            problems.append(f"notifications.{name} should be true or false")
    return n


def _agents(table: object, problems: list[str]) -> Agents:
    a = Agents()
    if not isinstance(table, dict):
        problems.append("[agents] should be a table")
        return a
    for name, value in table.items():
        if name != "stuck_after":
            problems.append(f"agents: no setting called {name}")
        elif isinstance(value, int | float) and not isinstance(value, bool) and value >= 0:
            a.stuck_after = float(value)
        else:
            problems.append("agents.stuck_after should be minutes (0 turns it off)")
    return a


def _review(table: object, problems: list[str]) -> Review:
    r = Review()
    if not isinstance(table, dict):
        problems.append("[review] should be a table")
        return r
    for name, value in table.items():
        if name != "marker":
            problems.append(f"review: no setting called {name}")
        elif isinstance(value, str) and value.strip():
            r.marker = value.strip()
        else:
            problems.append('review.marker should be some text, like "TOAGENT:"')
    return r


def _cost(table: object, problems: list[str]) -> Cost:
    c = Cost()
    if not isinstance(table, dict):
        problems.append("[cost] should be a table")
        return c
    for name, value in table.items():
        if name != "show":
            problems.append(f"cost: no setting called {name}")
        elif value in ("dollars", "tokens", "none"):
            c.show = value
        else:
            problems.append('cost.show should be "dollars", "tokens" or "none"')
    return c


def load(path: Path | None = None) -> Config:
    c = Config()
    try:
        data = tomllib.loads((path or paths.CONFIG_FILE).read_text())
    except FileNotFoundError:
        return c
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        c.problems.append(f"config.toml doesn't parse: {e}")
        return c
    for table, value in data.items():
        if table == "notifications":
            c.notifications = _notifications(value, c.problems)
        elif table == "agents":
            c.agents = _agents(value, c.problems)
        elif table == "review":
            c.review = _review(value, c.problems)
        elif table == "cost":
            c.cost = _cost(value, c.problems)
        else:
            c.problems.append(f"unknown table [{table}]")
    return c
