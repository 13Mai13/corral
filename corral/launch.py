"""corral: attach to the corral tmux session (sidebar + stage), creating it if needed.

Run it again from any terminal and it reattaches to the same window.
"""

import os
import re
import shlex
import shutil
import subprocess
import sys

from . import friendly, keys, paths


def _exe(name: str) -> str:
    """A sibling console script (works in a uv tool / pipx / project venv), else PATH."""
    here = os.path.join(os.path.dirname(sys.executable), name)
    return here if os.path.exists(here) else (shutil.which(name) or name)


def _settings() -> dict[str, str]:
    # The tmux server does not see this shell's env, so settings travel explicitly.
    return {k: v for k, v in os.environ.items() if k.startswith(paths.SETTING_PREFIXES)}


def _tmux(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["tmux", *args], capture_output=True, text=True)


def key_bindings(
    session: str, ctl: str, global_keys: dict[str, str] | None = None, keep: dict[str, str] | None = None
) -> list[list[str]]:
    """The tmux commands that bind the global keys, only inside `session`.

    Laid out for a small split keyboard: one modifier (Alt) plus thumb or home-row keys.
    Skips the Alt keys Claude's prompt uses (Alt+b/f/d word moves, Alt+Enter newline, Alt+p/t).
    `ctl` is a ready-to-run shell command for corral-ctl. `global_keys` (key → action)
    replaces the default keys, from keys.toml. `keep` (key → command) is what you had bound
    a key to before corral: outside the corral session the key still does that.
    """
    keep = keep or {}
    only = f"#{{==:#{{session_name}},{session}}}"

    def bind(key: str, action: str) -> list[str]:
        return ["bind", "-n", key, "if", "-F", only, action, keep.get(key, f"send-keys {key}")]

    def run(args: str) -> str:
        return f"run-shell -b {shlex.quote(f'{ctl} {args}')}"

    popup = "display-popup -E -w 80% -h 70% -T ' sessions ' " + shlex.quote(f"{ctl} recover-popup")
    gh_popup = "display-popup -E -w 80% -h 70% -T ' GitHub ' " + shlex.quote(f"{ctl} github-popup")
    actions = {
        "toggle": run("toggle #{pane_id}"),
        "next-waiting": run("next-waiting"),
        "next": run("cycle 1"),
        "previous": run("cycle -1"),
        "zoom": run("zoom"),
        "sessions": popup,
        "github": gh_popup,
    }
    chosen = keys.GLOBAL_KEYS if global_keys is None else global_keys
    cmds = [bind(key, actions[action]) for key, action in chosen.items()]
    cmds += [bind(f"M-{n}", run(f"goto {n}")) for n in range(1, 10)]
    return cmds


_BOUND = re.compile(r'^bind-key\s+(?:-r\s+)?(?:-N\s+(?:"(?:[^"\\]|\\.)*"|\S+)\s+)?-T\s+\S+\s+\S+\s+(.*)$')


def bound_command(line: str) -> str | None:
    """The command in a `tmux list-keys` line, or None if there's no binding."""
    m = _BOUND.match(line.strip())
    return m[1].strip() if m else None


def _kept_option(key: str) -> str:
    return "@corral_kept_" + key.encode().hex()  # (key names have characters options can't)


def kept_bindings(keys_: list[str]) -> dict[str, str]:
    """Your own bindings for these keys (key → command), saved in the tmux server the first
    time corral binds over them, so they keep working outside corral and come back on
    uninstall. A binding you change later is picked up the next time corral starts."""
    kept = {}
    for key in keys_:
        option = _kept_option(key)
        current = bound_command(_tmux("list-keys", "-T", "root", key).stdout)
        if current and "corral-ctl" not in current:  # yours, not corral's
            _tmux("set", "-g", option, current)
        saved = _tmux("show-options", "-gqv", option).stdout.rstrip("\n")
        if saved:
            kept[key] = saved
    return kept


def restore_bindings(keys_: list[str]) -> None:
    """Undo corral's bindings: yours come back, the rest are unbound."""
    for key in keys_:
        option = _kept_option(key)
        saved = _tmux("show-options", "-gqv", option).stdout.rstrip("\n")
        _tmux("unbind", "-n", key)
        if saved:  # what list-keys printed is valid tmux config: let tmux parse it
            subprocess.run(["tmux", "source-file", "-"], input=f"bind -n {key} {saved}\n", text=True,
                           capture_output=True)  # fmt: skip
            _tmux("set", "-gu", option)


# Bound by older versions; unbound so the keys reach the app again.
LEGACY_KEYS = ["M-0", "M-h", "M-j", "M-k", "M-l", "M-o", "M-`", "M-w"]


def configure(session: str, ctl: str) -> None:
    for args in (
        # Server-wide bits Claude Code wants.
        ["set", "-g", "focus-events", "on"],
        ["set", "-g", "extended-keys", "on"],
        # Session look: no status bar (the sidebar replaces it), titles go to the terminal.
        ["set", "-t", session, "status", "off"],
        ["set", "-t", session, "set-titles", "on"],
        ["set", "-t", session, "set-titles-string", "🐓 #{?#{@cc_stage},#{@cc_stage},corral}"],
        ["set", "-t", session, "remain-on-exit", "off"],
        ["set-hook", "-t", session, "pane-exited", f"run-shell -b {shlex.quote(f'{ctl} refill')}"],
    ):
        _tmux(*args)
    chosen = keys.load().globals
    for key in LEGACY_KEYS + [k for k in keys.GLOBAL_KEYS if k not in chosen]:
        _tmux("unbind", "-n", key)  # a default key you moved goes back to the app
    mine = [c[2] for c in key_bindings(session, ctl, chosen)]
    for args in key_bindings(session, ctl, chosen, kept_bindings(mine)):
        _tmux(*args)


def _migrate_state() -> None:
    """First run after the rename: carry the sidebar state (open set, order, …) over."""
    old, new = paths.LEGACY_STATE_DIR / "ui.json", paths.UI_FILE
    if old.exists() and not new.exists() and not paths.setting("STATE"):
        new.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(old, new)


def _preflight() -> bool:
    """The few checks corral can't start without (fast ones only; `corral doctor` does the rest).
    Problems are printed with their fix instead of failing later with a traceback."""
    from . import doctor

    p = doctor.Probe()
    checks = [doctor.check_tmux(p), doctor.check_jq(p)]
    agent = shlex.split(paths.setting("AGENT_CMD", "claude"))[0]
    if agent == "claude" and not p.which("claude"):  # a custom agent (or the demo) doesn't need Claude
        checks.append(doctor.check_claude(p))
    blocking = [c for c in checks if c.status == doctor.FAIL and c.name != "jq"]
    for c in checks:
        if c.status in (doctor.FAIL, doctor.WARN):
            print(f"🐓 {c.name}: {c.detail}" + (f"\n   → {c.fix}" if c.fix else ""), file=sys.stderr)
    if blocking:
        print("\ncorral can't start until that's fixed. `corral doctor` checks everything.", file=sys.stderr)
        return False
    return True


def _restore_sidebar(session: str, settings: dict[str, str]) -> None:
    """If the sidebar pane was closed by hand, put a new one back: on the left of the main
    window (beside whatever is on stage), or in a new main window if that's gone too."""
    roles = _tmux("list-panes", "-s", "-t", f"={session}", "-F", "#{@cc_role}").stdout.split()
    if "sidebar" in roles:
        return
    env_args = [a for k, v in settings.items() for a in ("-e", f"{k}={v}")]
    windows = _tmux("list-windows", "-t", f"={session}", "-F", "#{window_id} #{@cc_main}").stdout.split("\n")
    main = next((w.split()[0] for w in windows if w.endswith(" 1")), None)
    if main:
        args = ["split-window", "-hbd", "-l", str(paths.SIDEBAR_WIDTH), "-t", main]
    else:
        args = ["new-window", "-d", "-n", "main", "-t", f"={session}:"]
    pane = _tmux(*args, "-P", "-F", "#{pane_id}", *env_args, _exe("corral-sidebar")).stdout.strip()
    if not main:
        _tmux("set", "-w", "-t", pane, "@cc_main", "1")
    _tmux("set", "-p", "-t", pane, "@cc_role", "sidebar")
    _tmux("select-window", "-t", pane)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--demo" in argv:
        from . import demo

        return demo.main(argv)
    if argv[:1] == ["doctor"]:
        from . import doctor

        return doctor.main(argv[1:])
    if argv[:1] == ["plugin"]:
        from . import plugin

        return plugin.main(argv[1:])
    if argv[:1] == ["uninstall"]:
        from . import uninstall

        return uninstall.main(argv[1:])
    if argv[:1] == ["stop"]:
        from . import core

        moved = core.stop()
        if moved is None:
            print("🐓 corral isn't running.")
        else:
            n = f"{moved} running session{'s' * (moved != 1)}"
            print(f"🐓 corral stopped. {n} kept running: tmux attach -t {core.KEEP_SESSION}")
            print("   Start corral again to bring them back in (if you let it move sessions in).")
        return 0
    if argv[:1] == ["setup"]:
        from . import setup

        return setup.main(argv[1:])
    if any(a in ("-h", "--help") for a in argv):
        print(
            "usage: corral [--no-attach]\n       corral --demo [--no-attach]\n       corral doctor [--report]\n       corral plugin install|update|status|uninstall\n       corral stop\n       corral uninstall\n       corral setup\n\n"
            "Open (or reattach to) the sidebar for your Claude Code sessions in tmux.\n"
            "`corral doctor` checks what corral needs and tells you how to fix what's missing."
        )
        return 0
    from . import setup

    if setup.first_run():
        if not setup.Wizard().run():
            return 1
        try:
            input("\n  Press Enter to open corral. ")
        except (EOFError, KeyboardInterrupt):
            return 0
    elif not _preflight():
        return 1
    _migrate_state()
    session = paths.TMUX_SESSION
    settings = _settings()
    env_prefix = " ".join(shlex.quote(f"{k}={v}") for k, v in settings.items())
    ctl = (f"env {env_prefix} " if env_prefix else "") + shlex.quote(_exe("corral-ctl"))

    if _tmux("has-session", "-t", f"={session}").returncode != 0:
        size = shutil.get_terminal_size((200, 50))
        env_args = [a for k, v in settings.items() for a in ("-e", f"{k}={v}")]
        _tmux(
            "new-session", "-d", "-s", session, "-n", "main",
            "-x", str(size.columns), "-y", str(size.lines),
            "-c", os.path.expanduser("~"), *env_args, _exe("corral-sidebar"),
        )  # fmt: skip
        _tmux("set", "-w", "-t", f"{session}:main", "@cc_main", "1")
        _tmux("set", "-p", "-t", f"{session}:main.{{top-left}}", "@cc_role", "sidebar")
    else:
        _restore_sidebar(session, settings)
    configure(session, ctl)
    if sys.stdin.isatty():  # only with someone to answer: asks once, the first time it matters
        from . import core

        core.offer_adoption(input)

    if "--no-attach" in argv:
        return 0
    if os.environ.get("TMUX"):
        os.execvp("tmux", ["tmux", "switch-client", "-t", f"={session}"])
    os.execvp("tmux", ["tmux", "attach", "-t", f"={session}"])


def cli() -> int:
    return friendly.run(main, "corral")


if __name__ == "__main__":
    sys.exit(cli())
