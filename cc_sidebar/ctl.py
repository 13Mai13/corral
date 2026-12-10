"""cc-ctl: the commands tmux keybindings and popups call."""

import argparse
import shutil
import signal
import subprocess
import sys
import time

from . import core


def _new_popup() -> int:
    fzf = shutil.which("fzf")
    dirs = core.recent_dirs()
    if fzf:
        res = subprocess.run([fzf, "--prompt", "directory> ", "--height", "100%",
                              "--header", "New Claude session: pick a directory (Esc to cancel)"],
                             input="\n".join(dirs), capture_output=False,
                             stdout=subprocess.PIPE, text=True)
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


def _placeholder() -> int:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    print("\n\n   No Claude session here yet.\n\n"
          "   n in the sidebar      new session\n"
          "   Alt+0                 go to the sidebar\n")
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
    for name in ("back", "next-waiting", "sidebar", "zoom", "refill", "adopt", "new-popup",
                 "placeholder", "status"):
        sub.add_parser(name)
    args = ap.parse_args(argv)

    if args.cmd == "placeholder":
        return _placeholder()
    if args.cmd == "new-popup":
        return _new_popup()
    if args.cmd == "status":
        return _status()

    w = core.snapshot()
    if args.cmd == "goto":
        core.goto_index(w, args.n)
    elif args.cmd == "back":
        core.back(w)
    elif args.cmd == "next-waiting":
        core.next_waiting(w)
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
