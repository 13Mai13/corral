"""cc-ctl: the commands tmux keybindings and popups call."""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time

from . import core, recover, store
from .sessions import ago, read_claude_sessions


def _new_popup() -> int:
    fzf = shutil.which("fzf")
    dirs = core.recent_dirs()
    if fzf:
        res = subprocess.run(
            [
                fzf,
                "--prompt",
                "directory> ",
                "--height",
                "100%",
                "--header",
                "New Claude session: pick a directory (Esc to cancel)",
            ],
            input="\n".join(dirs),
            capture_output=False,
            stdout=subprocess.PIPE,
            text=True,
        )
        directory = res.stdout.strip()
    else:
        directory = input("Directory: ").strip()
    if not directory:
        return 1
    try:
        name = input(f"\n{directory}\nName (Enter to let Claude pick): ").strip()
    except EOFError:
        name = ""
    core.new_session(directory, name)
    return 0


def _recover_popup() -> int:
    """Pick a closed session to resume, or bring back everything open last time."""
    live = {s.session_id for s in read_claude_sessions()}
    last = recover.restorable(store.load().get("last_open", []), live)
    closed = recover.closed_sessions(live)
    if not closed and not last:
        print("\n  Nothing to recover: no closed sessions found.")
        time.sleep(2)
        return 1
    now = time.time()
    rows = []
    if last:
        rows.append(
            ("all", f"↺ all {len(last)} open last time: " + ", ".join(e.get("name") or "?" for e in last))
        )
    for c in closed:
        folder = os.path.basename(c.cwd)[:22]
        rows.append((c.session_id, f"{ago(c.last_active, now):>7}  {folder:<22}  {c.label}"))

    fzf = shutil.which("fzf")
    if fzf:
        res = subprocess.run(
            [
                fzf,
                "--prompt",
                "recover> ",
                "--height",
                "100%",
                "--delimiter",
                "\t",
                "--with-nth",
                "2..",
                "--no-sort",
                "--header",
                "Resume a closed Claude session (type to filter, Esc to cancel)",
            ],
            input="\n".join(f"{k}\t{label}" for k, label in rows),
            stdout=subprocess.PIPE,
            text=True,
        )
        key = res.stdout.split("\t", 1)[0].strip()
    else:
        for i, (_, label) in enumerate(rows, 1):
            print(f"{i:>3}  {label}")
        try:
            pick = input("\nNumber (Enter to cancel): ").strip()
        except EOFError:
            pick = ""
        key = rows[int(pick) - 1][0] if pick.isdigit() and 0 < int(pick) <= len(rows) else ""
    if not key:
        return 1
    if key == "all":
        core.restore(last)
    else:
        c = next(c for c in closed if c.session_id == key)
        core.resume(c.session_id, c.cwd)
    return 0


def _placeholder() -> int:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    print(
        "\n\n   No Claude session here yet.\n\n"
        "   n in the sidebar      new session\n"
        "   u in the sidebar      recover a session\n"
        "   Alt+Space             go to the sidebar\n"
        "   ? in the sidebar      all keys\n"
    )
    while True:
        time.sleep(3600)


def _status() -> int:
    w = core.snapshot()
    st = w.stage
    for i, s in enumerate(w.sessions, 1):
        mark = ">" if st and s.pane_id == st.id else " "
        print(f"{mark}{i:>2} {s.state:<10} {s.pane_id:<5} {s.display_name}  ({s.cwd})")
    for s in w.outside:
        print(f"  -- outside {s.pane.session if s.pane else '?'}: {s.display_name}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="cc-ctl")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("goto")
    g.add_argument("n", type=int)
    c = sub.add_parser("cycle")
    c.add_argument("step", type=int)
    t = sub.add_parser("toggle")
    t.add_argument("pane", nargs="?", default="")
    for name in (
        "back",
        "next-waiting",
        "prev-waiting",
        "stage",
        "sidebar",
        "zoom",
        "refill",
        "adopt",
        "new-popup",
        "recover-popup",
        "placeholder",
        "status",
    ):
        sub.add_parser(name)
    args = ap.parse_args(argv)

    if args.cmd == "placeholder":
        return _placeholder()
    if args.cmd == "new-popup":
        return _new_popup()
    if args.cmd == "recover-popup":
        return _recover_popup()
    if args.cmd == "status":
        return _status()

    w = core.snapshot()
    if args.cmd == "goto":
        core.goto_index(w, args.n)
    elif args.cmd == "back":
        core.back(w)
    elif args.cmd == "next-waiting":
        core.next_waiting(w)
    elif args.cmd == "prev-waiting":
        core.next_waiting(w, -1)
    elif args.cmd == "cycle":
        core.cycle(w, args.step)
    elif args.cmd == "toggle":
        core.toggle_focus(w, args.pane)
    elif args.cmd == "stage":
        core.focus_stage(w)
    elif args.cmd == "sidebar":
        core.focus_sidebar(w)
    elif args.cmd == "zoom":
        core.zoom(w)
    elif args.cmd == "adopt":
        n = core.adopt(w)
        if n:
            core.refill(core.snapshot())
        print(f"adopted {n} pane(s)")
    elif args.cmd == "refill":
        core.refill(w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
