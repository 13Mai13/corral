"""A stand-in for Claude Code, for tests and `corral --demo`.

It leaves the same traces corral reads from a real Claude session:
- a session file in $CLAUDE_CONFIG_DIR/sessions/<pid>.json (name, folder, busy/idle)

- hook events in $CORRAL_STATE/events/<session>.json, like the corral plugin writes
- a transcript in $CLAUDE_CONFIG_DIR/projects/<folder>/<session>.jsonl (folder, title, token usage)

Drive it by typing into its pane, like a person: a line of text is a task,
`/ask <tool>` asks for permission (answer `y`), `/rename <name>` renames the session,
`/hang` stays busy without a sound (a stuck agent).

Run: python -m corral.fakeagent [-n NAME] [--resume SESSION_ID]
"""

import argparse
import json
import os
import shutil
import signal
import sys
import threading
import time
import uuid
from pathlib import Path

from . import paths


def transcript_path(cwd: str, session_id: str, projects: Path | None = None) -> Path:
    folder = "-" + cwd.strip("/").replace("/", "-").replace(".", "-")  # like Claude's naming
    return (projects or paths.PROJECTS_DIR) / folder / f"{session_id}.jsonl"


PASTE_START, PASTE_END = "\x1b[200~", "\x1b[201~"  # what a terminal wraps a paste in


def append(path: Path, session_id: str, row: dict, when: float | None = None) -> None:
    """One transcript row, in Claude's format."""
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(when or time.time()))
    with path.open("a") as f:
        f.write(json.dumps({"sessionId": session_id, "timestamp": stamp, **row}) + "\n")


def reply(tokens_out: int = 1_200, cached: int = 40_000) -> dict:
    """An assistant reply with the token usage corral prices for today's spend."""
    usage = {"input_tokens": 3_000, "output_tokens": tokens_out, "cache_read_input_tokens": cached}
    return {"type": "assistant", "message": {"id": f"msg_{uuid.uuid4().hex[:24]}", "model": "claude-opus-5-5",
                                             "usage": usage}}  # fmt: skip


def write_closed_session(
    projects: Path, cwd: str, session_id: str, title: str, replies: int, when: float
) -> None:
    """A finished conversation from earlier, as `claude` leaves it on disk (for the demo)."""
    path = transcript_path(cwd, session_id, projects)
    append(
        path, session_id, {"type": "user", "cwd": cwd, "entrypoint": "cli", "message": {"role": "user"}}, when
    )
    append(path, session_id, {"type": "custom-title", "customTitle": title}, when)
    for i in range(replies):  # a real working session: long contexts, longer answers
        append(path, session_id, reply(tokens_out=6_000, cached=300_000), when + 60 * (i + 1))
    os.utime(path, (when + 60 * replies, when + 60 * replies))


class FakeAgent:
    def __init__(
        self,
        name: str = "",
        session_id: str = "",
        work: float = 4.0,
        exit_delay: float = 0.0,
        hooks: bool = True,
    ) -> None:
        self.hooks = hooks  # False: like Claude without the corral plugin (no hook events)
        self.work = work  # seconds a task takes
        self.exit_delay = exit_delay  # seconds it takes to shut down
        self.pid = os.getpid()
        self.session_id = session_id or str(uuid.uuid4())
        self.name = name
        self.cwd = os.getcwd()
        self.started_at = time.time()
        self.status = "idle"
        self.asking = False  # waiting for a permission answer
        self.shown = ""  # what the screen says now, to redraw after a resize
        self.session_file = paths.SESSIONS_DIR / f"{self.pid}.json"
        self.transcript = transcript_path(self.cwd, self.session_id)
        if not self.name:
            self.name = self.saved_title()

    def saved_title(self) -> str:
        """The title in an existing transcript (a resumed session keeps its name)."""
        try:
            rows = [json.loads(line) for line in self.transcript.read_text().splitlines() if line.strip()]
        except (OSError, ValueError):
            return ""
        return next((r["customTitle"] for r in reversed(rows) if r.get("type") == "custom-title"), "")

    def append(self, row: dict) -> None:
        append(self.transcript, self.session_id, row)

    def start_transcript(self) -> None:
        if not self.transcript.exists():
            self.append({"type": "user", "cwd": self.cwd, "entrypoint": "cli", "message": {"role": "user"}})
        if self.name:
            self.append({"type": "custom-title", "customTitle": self.name})

    def register(self) -> None:
        now_ms = int(time.time() * 1000)
        data = {
            "pid": self.pid,
            "sessionId": self.session_id,
            "cwd": self.cwd,
            "name": self.name,
            "nameSource": "user" if self.name else "derived",
            "status": self.status,
            "startedAt": int(self.started_at * 1000),
            "statusUpdatedAt": now_ms,
            "kind": "interactive",
        }
        paths.SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = self.session_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        os.replace(tmp, self.session_file)

    def later(self, action) -> None:
        """Run `action` after a task's duration. A background thread, so a stopped agent
        never comes back to write into a folder that may be gone."""
        timer = threading.Timer(self.work, action)
        timer.daemon = True
        timer.start()

    def unregister(self, *_args) -> None:
        time.sleep(self.exit_delay)  # a real agent can take a moment to shut down
        self.session_file.unlink(missing_ok=True)
        sys.exit(0)

    def run(self, first: str = "") -> None:
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            signal.signal(sig, self.unregister)
        signal.signal(signal.SIGWINCH, lambda *_: self.draw(self.shown))  # resized: redraw, like a real TUI
        self.start_transcript()
        self.register()
        sys.stdout.write("\033[?2004h")  # bracketed paste on, as Claude: a paste arrives as one prompt
        self.draw()
        if first:  # a first message given on the command line
            self.handle(first)
        pasted: list[str] | None = None
        for raw in sys.stdin:  # each line typed at the prompt, or a paste between its markers
            line = raw.rstrip("\n")
            if pasted is None and PASTE_START in line:
                pasted, line = [], line.split(PASTE_START, 1)[1]
            if pasted is None:
                self.handle(line.strip())
            elif PASTE_END in line:
                pasted.append(line.split(PASTE_END, 1)[0])
                self.handle("\n".join(pasted).strip())
                pasted = None
            else:
                pasted.append(line)
        while True:  # stdin closed: keep the session alive, like an idle agent
            time.sleep(3600)

    def event(self, name: str, **extra) -> None:
        """What the corral plugin's hook would record for this session (nothing without hooks)."""
        if not self.hooks:
            return
        paths.EVENTS_DIR.mkdir(parents=True, exist_ok=True)
        data = {"event": name, "type": None, "message": None, "ts": int(time.time()), **extra}
        (paths.EVENTS_DIR / f"{self.session_id}.json").write_text(json.dumps(data))

    def draw(self, message: str = "") -> None:
        """Claude's screen, roughly: a message, then the prompt box (a ─ border, `❯`, a ─ border)
        with the cursor after `❯`, so text you type shows up in the box like in Claude."""
        self.shown = message
        width = shutil.get_terminal_size((80, 24)).columns
        border = "─" * width
        sys.stdout.write("\033[2J\033[H")  # clear, home
        sys.stdout.write(f"✻ {self.name or 'fake agent'} · {message or self.status}\n\n")
        sys.stdout.write(f"{border}\n❯ \n{border}\033[1A\r\033[2C")
        sys.stdout.flush()

    def handle(self, line: str) -> None:
        if not line:
            return
        if line.startswith("/rename "):
            self.name = line[len("/rename ") :].strip()
            self.append({"type": "custom-title", "customTitle": self.name})
            self.register()
            self.draw("renamed")
            return
        if self.asking and line.lower() in ("y", "yes", "1"):
            self.asking = False
            self.event("PostToolUse")  # what the hook records after an approved tool runs
            self.draw("allowed; carrying on")
            self.later(self.finish)
            return
        self.status = "busy"
        self.register()
        self.append({"type": "user", "message": {"role": "user", "content": line}})  # as Claude records it
        self.event("UserPromptSubmit")  # the first thing the hooks report, as Claude's do
        if line.startswith("/ask"):
            self.asking = True
            tool = line[4:].strip() or "a tool"
            self.event(
                "Notification",
                type="permission_prompt",
                message=f"Claude needs your permission to use {tool}",
            )
            self.draw(f"wants to run {tool} · type y to allow")
            return
        if line == "/hang":  # busy, and silent from now on: what a stuck agent looks like
            self.draw("working on: /hang")
            return
        self.draw(f"working on: {line}")
        self.event("PreToolUse", tool="Bash", detail=line)  # the step it runs, as the hook reports it
        self.progress()
        self.later(self.finish)

    def progress(self) -> None:
        """While working, write a step to the transcript every half second, as Claude does."""
        if self.status != "busy" or self.asking:
            return
        self.append({"type": "system", "subtype": "progress", "content": "working…"})
        timer = threading.Timer(0.5, self.progress)
        timer.daemon = True
        timer.start()

    def finish(self) -> None:
        self.append(reply())
        self.status = "idle"
        self.register()
        self.event("Stop")
        self.draw("done")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="fakeagent")
    ap.add_argument("-n", "--name", default="")
    ap.add_argument("--resume", default="")
    ap.add_argument("--work", type=float, default=4.0, help="seconds a task takes")
    ap.add_argument("--exit-delay", type=float, default=0.0, help="seconds it takes to shut down")
    ap.add_argument("--no-hooks", action="store_true", help="like Claude without the corral plugin")
    ap.add_argument("prompt", nargs="?", default="", help='a first message, like `claude "…"`')
    args = ap.parse_args(argv)
    FakeAgent(args.name, args.resume, args.work, args.exit_delay, hooks=not args.no_hooks).run(args.prompt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
