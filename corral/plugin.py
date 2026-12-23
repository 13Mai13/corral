"""`corral plugin install | update | status | uninstall`: manage the Claude Code hooks.

The plugin is what tells corral a session is asking for permission. It lives in this
repo's marketplace (`13Mai13/corral`); these commands wrap `claude plugin …`.
"""

import sys
from collections.abc import Callable

from . import doctor

MARKETPLACE_SOURCE = "13Mai13/corral"
MARKETPLACE = "corral"
PLUGIN = "corral@corral"
OLD_PLUGIN, OLD_MARKETPLACE = "agent-multiplexer@agent-multiplexer", "agent-multiplexer"

Runner = Callable[..., tuple[int, str]]


def _say(msg: str) -> None:
    print(msg, flush=True)


def _ok(run: Runner, *cmd: str) -> bool:
    code, out = run(*cmd)
    if code != 0:
        _say(f"   ✗ {' '.join(cmd)}\n     {out.strip().splitlines()[-1] if out.strip() else 'failed'}")
    return code == 0


def _installed(run: Runner) -> tuple[bool, bool]:
    """(corral plugin installed, old agent-multiplexer plugin installed)."""
    _, out = run("claude", "plugin", "list")
    return "corral@corral" in out, "agent-multiplexer@" in out


def _has_marketplace(run: Runner, name: str) -> bool:
    _, out = run("claude", "plugin", "marketplace", "list")
    return any(line.strip().lstrip("❯").strip() == name for line in out.splitlines())


def install(run: Runner) -> int:
    mine, old = _installed(run)
    if old:
        _say("🐓 Removing the old agent-multiplexer plugin…")
        _ok(run, "claude", "plugin", "uninstall", OLD_PLUGIN)
        if _has_marketplace(run, OLD_MARKETPLACE):
            _ok(run, "claude", "plugin", "marketplace", "remove", OLD_MARKETPLACE)
    if mine:
        _say("🐓 The corral plugin is already installed. (`corral plugin update` gets the latest.)")
        return 0
    if not _has_marketplace(run, MARKETPLACE):
        _say(f"🐓 Adding the corral marketplace ({MARKETPLACE_SOURCE})…")
        if not _ok(run, "claude", "plugin", "marketplace", "add", MARKETPLACE_SOURCE):
            return 1
    _say("🐓 Installing the corral plugin…")
    if not _ok(run, "claude", "plugin", "install", PLUGIN):
        return 1
    _say("   Done. Sessions you start from now on report their status; restart older ones to include them.")
    return 0


def update(run: Runner) -> int:
    if not _installed(run)[0]:
        _say("🐓 The corral plugin isn't installed yet; installing it.")
        return install(run)
    _say("🐓 Updating the corral plugin…")
    ok = _ok(run, "claude", "plugin", "marketplace", "update", MARKETPLACE) and _ok(
        run, "claude", "plugin", "update", PLUGIN
    )
    if ok:
        _say("   Done. Restart Claude sessions to load the new hooks.")
    return 0 if ok else 1


def uninstall(run: Runner) -> int:
    mine, _ = _installed(run)
    if mine:
        _ok(run, "claude", "plugin", "uninstall", PLUGIN)
    if _has_marketplace(run, MARKETPLACE):
        _ok(run, "claude", "plugin", "marketplace", "remove", MARKETPLACE)
    _say("🐓 The corral plugin is removed." if mine else "🐓 The corral plugin wasn't installed.")
    return 0


def not_reporting(sessions, read_event) -> list:
    """Live sessions with no hook event yet: started before the plugin, or idle since starting."""
    return [s for s in sessions if read_event(s.session_id) is None]


def status(probe: doctor.Probe) -> int:
    from .sessions import read_claude_sessions, read_event

    checks = [doctor.check_plugin(probe), doctor.check_jq(probe), doctor.check_hooks(probe)]
    print(doctor.render(checks, color=sys.stdout.isatty()).split("\n\n", 1)[1].rsplit("\n\n", 1)[0])
    quiet = not_reporting(read_claude_sessions(), read_event)
    if quiet:
        print(f"\n  {len(quiet)} running session{'s' * (len(quiet) != 1)} haven't reported yet "
              "(started before the plugin, or idle since starting):")  # fmt: skip
        for s in quiet[:10]:
            print(f"    · {s.display_name}")
        print("  Restart them to get their status, e.g. close with x and bring back with u.")
    return 0


USAGE = """usage: corral plugin install | update | status | uninstall

The Claude Code plugin is what lets corral show when a session asks for permission.
  install    add the corral marketplace and install the plugin (removes the old one)
  update     get the latest plugin version
  status     is it installed, enabled, and are sessions reporting?
  uninstall  remove the plugin and its marketplace"""


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "status"
    p = doctor.Probe()
    if cmd in ("install", "update", "uninstall") and not p.which("claude"):
        print("🐓 The `claude` command isn't on PATH; install Claude Code first.", file=sys.stderr)
        return 1
    actions = {"install": install, "update": update, "uninstall": uninstall}
    if cmd in actions:
        return actions[cmd](p.run)
    if cmd == "status":
        return status(p)
    print(USAGE)
    return 0 if cmd in ("-h", "--help", "help") else 2
