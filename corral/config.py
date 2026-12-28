"""Your settings in config.toml (keys live in keys.toml). Never fails: what it can't use is
skipped, listed in `problems`, and shown by `corral doctor`.

    [notifications]
    finished = true          # an agent in the background finished
    permission = true        # an agent in the background asks for permission
    github = true            # new GitHub activity
    spend = true             # the daily spend reached 80% / 95% of the cap
    sound = "Submarine"      # a macOS sound name; "" for silent
    mute = ["~/scratch"]     # agents in these folders (and below) never notify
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
    sound: str = "Submarine"
    mute: list[str] = field(default_factory=list)

    def muted(self, folder: str) -> bool:
        return any(folder == m or folder.startswith(m + os.sep) for m in self.mute)


@dataclass
class Config:
    notifications: Notifications = field(default_factory=Notifications)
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
        else:
            c.problems.append(f"unknown table [{table}]")
    return c
