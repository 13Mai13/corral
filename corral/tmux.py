import subprocess
from dataclasses import dataclass

from . import debug

FIELDS = [
    "pane_id",
    "pane_pid",
    "pane_tty",
    "session_name",
    "session_attached",
    "window_id",
    "pane_current_command",
    "pane_title",
    "pane_width",
    "@cc_role",
    "@cc_main",
]


@dataclass(frozen=True)
class Pane:
    id: str
    pid: int
    tty: str
    session: str
    attached: bool
    window: str
    command: str
    title: str
    width: int
    role: str  # "sidebar", "placeholder" or ""
    in_main: bool  # pane sits in the corral main window


# Asked every second; logged only when they fail, so the debug log stays readable.
QUERIES = {"list-panes", "list-windows", "list-sessions", "display-message", "show-options", "has-session"}


def run(*args: str, check: bool = False, input: str | None = None) -> str:
    res = subprocess.run(["tmux", *args], capture_output=True, text=True, input=input)
    if res.returncode != 0 or (args and args[0] not in QUERIES):
        debug.log("tmux", args=list(args), code=res.returncode, err=res.stderr.strip()[:300])
    if check and res.returncode != 0:
        raise RuntimeError(f"tmux {' '.join(args)}: {res.stderr.strip()}")
    return res.stdout


def list_panes() -> list[Pane]:
    fmt = "\t".join("#{" + f + "}" for f in FIELDS)
    panes = []
    for line in run("list-panes", "-a", "-F", fmt).splitlines():
        p = line.split("\t")
        if len(p) != len(FIELDS):
            continue
        panes.append(
            Pane(
                id=p[0],
                pid=int(p[1] or 0),
                tty=p[2],
                session=p[3],
                attached=p[4] not in ("", "0"),
                window=p[5],
                command=p[6],
                title=p[7],
                width=int(p[8] or 0),
                role=p[9],
                in_main=p[10] == "1",
            )
        )
    return panes


def capture(pane_id: str) -> str:
    return run("capture-pane", "-e", "-p", "-t", pane_id)


def has_session(name: str) -> bool:
    return subprocess.run(["tmux", "has-session", "-t", f"={name}"], capture_output=True).returncode == 0
