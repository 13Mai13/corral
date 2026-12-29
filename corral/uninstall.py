"""`corral uninstall`: remove corral's keys, hooks and state without stopping any agent.

Running Claude sessions are moved out of the corral tmux session into a plain one
(`claude`) before corral's own panes (sidebar, placeholders) are closed.
"""

import shutil

from . import core, launch, paths, plugin, review, tmux

KEEP_SESSION = core.KEEP_SESSION  # where running sessions go


def plan(world: core.World) -> dict:
    """What uninstall will do, computed from the current tmux state (pure)."""
    in_corral = [p for p in world.panes if p.session == paths.TMUX_SESSION]
    keep = [s.pane_id for s in world.sessions]
    return {
        "session_exists": bool(in_corral),
        "move": keep,  # running agents to move out
        "close": [p.id for p in in_corral if p.id not in keep],  # sidebar, placeholders, shells
        "unguard": sorted(r for r, done in (world.ui.get("guarded") or {}).items() if done == "installed"),
    }


def _keys() -> list[str]:
    return [c[2] for c in launch.key_bindings(paths.TMUX_SESSION, "x")]


def describe(p: dict, keep_plugin: bool, keep_state: bool) -> str:
    lines = ["🐓 corral uninstall will:"]
    if p["move"]:
        n = len(p["move"])
        lines.append(f"  · move {n} running session{'s' * (n != 1)} to a plain tmux session `{KEEP_SESSION}` "
                     f"(they keep running: `tmux attach -t {KEEP_SESSION}`)")  # fmt: skip
    if p["session_exists"]:
        lines.append(f"  · close the `{paths.TMUX_SESSION}` tmux session (sidebar and placeholders only)")
    lines.append("  · remove corral's Alt key bindings from tmux")
    if p.get("unguard"):
        n = len(p["unguard"])
        lines.append(
            f"  · take its TOAGENT: pre-commit hook out of {n} repo{'s' * (n != 1)} (a hook you had comes back)"
        )
    if not keep_plugin:
        lines.append("  · uninstall the corral Claude Code plugin and its marketplace")
    if not keep_state:
        lines.append(
            f"  · delete corral's state folder ({str(paths.STATE_DIR).replace(str(paths.Path.home()), '~')})"
        )
    lines.append("  It doesn't touch your Claude sessions, transcripts or settings.")
    return "\n".join(lines)


def run(p: dict, keep_plugin: bool, keep_state: bool) -> int:
    with core.pane_lock():  # until corral is closed, the sidebar can't move anything back in
        core.release(p["move"])
        launch.restore_bindings(_keys())  # yours come back; corral's are just unbound
        if p["session_exists"]:
            tmux.run("kill-session", "-t", f"={paths.TMUX_SESSION}")
    for repo in p.get("unguard", []):
        review.remove_git_guard(repo)
    if not keep_plugin and shutil.which("claude"):
        from .doctor import Probe

        plugin.uninstall(Probe().run)
    if not keep_state:
        shutil.rmtree(paths.STATE_DIR, ignore_errors=True)
    print("🐓 Done. To remove the program itself: `uv tool uninstall corral-agents` (or pipx / brew).")
    if p["move"]:
        print(f"   Your running sessions are in tmux session `{KEEP_SESSION}`: tmux attach -t {KEEP_SESSION}")
    return 0


USAGE = """usage: corral uninstall [--yes] [--keep-plugin] [--keep-state]

Removes corral's tmux keys and session, its Claude Code plugin and its state.
Running agents are moved to a plain tmux session first, so nothing stops."""


def main(argv: list[str]) -> int:
    if any(a in ("-h", "--help") for a in argv):
        print(USAGE)
        return 0
    keep_plugin, keep_state = "--keep-plugin" in argv, "--keep-state" in argv
    p = (
        plan(core.snapshot())
        if shutil.which("tmux")
        else {"session_exists": False, "move": [], "close": [], "unguard": []}
    )
    print(describe(p, keep_plugin, keep_state))
    if "--yes" not in argv:
        try:
            if input("\nContinue? [y/N] ").strip().lower() != "y":
                print("Nothing changed.")
                return 1
        except (EOFError, KeyboardInterrupt):
            print("\nNothing changed.")
            return 1
    return run(p, keep_plugin, keep_state)
