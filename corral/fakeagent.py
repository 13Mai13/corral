"""A stand-in for Claude Code, for tests and `corral --demo`.

It leaves the same traces corral reads from a real Claude session:
- a session file in $CLAUDE_CONFIG_DIR/sessions/<pid>.json (name, folder, busy/idle)

- hook events in $CORRAL_STATE/events/<session>.json, like the corral plugin writes
- a transcript in $CLAUDE_CONFIG_DIR/projects/<folder>/<session>.jsonl (folder, title)

Drive it by typing into its pane, like a person: a line of text is a task,
`/ask <tool>` asks for permission, `/rename <name>` renames the session.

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

from . import paths


class FakeAgent:
    def __init__(self, name: str = "", session_id: str = "", work: float = 4.0) -> None:
        self.work = work  # seconds a task takes
        self.pid = os.getpid()
        self.session_id = session_id or str(uuid.uuid4())
        self.name = name
        self.cwd = os.getcwd()
        self.started_at = time.time()
        self.status = "idle"
        self.session_file = paths.SESSIONS_DIR / f"{self.pid}.json"
        folder = "-" + self.cwd.strip("/").replace("/", "-").replace(".", "-")  # like Claude's naming
        self.transcript = paths.PROJECTS_DIR / folder / f"{self.session_id}.jsonl"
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
        self.transcript.parent.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
        with self.transcript.open("a") as f:
            f.write(json.dumps({"sessionId": self.session_id, "timestamp": stamp, **row}) + "\n")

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

    def unregister(self, *_args) -> None:
        self.session_file.unlink(missing_ok=True)
        sys.exit(0)

    def run(self) -> None:
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            signal.signal(sig, self.unregister)
        self.start_transcript()
        self.register()
        self.draw()
        for line in sys.stdin:  # each line typed at the prompt
            self.handle(line.strip())
        while True:  # stdin closed: keep the session alive, like an idle agent
            time.sleep(3600)

    def event(self, name: str, **extra) -> None:
        """What the corral plugin's hook would record for this session."""
        paths.EVENTS_DIR.mkdir(parents=True, exist_ok=True)
        data = {"event": name, "type": None, "message": None, "ts": int(time.time()), **extra}
        (paths.EVENTS_DIR / f"{self.session_id}.json").write_text(json.dumps(data))

    def draw(self, message: str = "") -> None:
        """Claude's screen, roughly: a message, then the prompt box (a ─ border, `❯`, a ─ border)
        with the cursor after `❯`, so text you type shows up in the box like in Claude."""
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
        self.status = "busy"
        self.register()
        if line.startswith("/ask"):
            tool = line[4:].strip() or "a tool"
            self.event(
                "Notification",
                type="permission_prompt",
                message=f"Claude needs your permission to use {tool}",
            )
            return
        threading.Timer(self.work, self.finish).start()

    def finish(self) -> None:
        self.status = "idle"
        self.register()
        self.event("Stop")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="fakeagent")
    ap.add_argument("-n", "--name", default="")
    ap.add_argument("--resume", default="")
    ap.add_argument("--work", type=float, default=4.0, help="seconds a task takes")
    args = ap.parse_args(argv)
    FakeAgent(args.name, args.resume, args.work).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
