"""`corral doctor`: check everything corral depends on and say how to fix what's missing.

Each check gets a Probe (which programs exist, what commands print, which files exist),
so tests can describe a machine without touching the real one.
"""

import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import config, keys, paths

OK, WARN, FAIL, INFO = "ok", "warn", "fail", "info"
MIN_TMUX = (3, 2)


@dataclass
class Check:
    name: str
    status: str  # ok | warn | fail | info
    detail: str
    fix: str = ""


@dataclass
class Probe:
    """The machine, as the checks see it. Real by default; tests pass fakes."""

    which: Callable[[str], str | None] = shutil.which
    env: dict = field(default_factory=lambda: dict(os.environ))
    home: Path = field(default_factory=Path.home)
    now: float = field(default_factory=time.time)

    def run(self, *cmd: str, timeout: float = 15) -> tuple[int, str]:
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            return 127, str(e)
        return res.returncode, (res.stdout or "") + (res.stderr or "")

    def read(self, path: Path) -> str | None:
        try:
            return Path(path).read_text(encoding="utf-8")
        except OSError:
            return None

    def newest_mtime(self, folder: Path) -> float | None:
        try:
            times = [e.stat().st_mtime for e in os.scandir(folder) if e.is_file()]
        except OSError:
            return None
        return max(times) if times else None

    def writable(self, folder: Path) -> bool:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            probe = folder / ".doctor-write-test"
            probe.write_text("ok")
            probe.unlink()
            return True
        except OSError:
            return False


def install_hint(pkg: str, p: Probe) -> str:
    if p.which("brew"):
        return f"brew install {pkg}"
    if p.which("apt-get"):
        return f"sudo apt-get install {pkg}"
    return f"install {pkg} with your package manager"


# ---- the checks ---------------------------------------------------------------------------


def check_tmux(p: Probe) -> Check:
    if not p.which("tmux"):
        return Check("tmux", FAIL, "not installed; corral runs inside tmux", install_hint("tmux", p))
    code, out = p.run("tmux", "-V")
    m = re.search(r"(\d+)\.(\d+)", out)
    if code != 0 or not m:
        return Check("tmux", WARN, f"couldn't read the version ({out.strip() or 'no output'})")
    version = (int(m.group(1)), int(m.group(2)))
    if version < MIN_TMUX:
        return Check(
            "tmux", FAIL, f"{out.strip()} is too old; corral needs 3.2 or newer", install_hint("tmux", p)
        )
    return Check("tmux", OK, out.strip())


def check_claude(p: Probe) -> Check:
    if not p.which("claude"):
        return Check(
            "Claude Code",
            FAIL,
            "the `claude` command isn't on PATH, so corral can't start sessions",
            "install Claude Code: https://docs.claude.com/en/docs/claude-code",
        )
    code, out = p.run("claude", "--version")
    version = out.strip().splitlines()[0] if code == 0 and out.strip() else "installed"
    return Check("Claude Code", OK, version)


def check_jq(p: Probe) -> Check:
    if p.which("jq"):
        return Check("jq", OK, "installed")
    return Check(
        "jq",
        FAIL,
        "missing: the plugin's hooks need it, so no session will show 'asks permission'",
        install_hint("jq", p),
    )


def check_fzf(p: Probe) -> Check:
    if p.which("fzf"):
        return Check("fzf", OK, "installed")
    return Check("fzf", INFO, "optional; pickers fall back to numbered lists", install_hint("fzf", p))


def check_notifier(p: Probe) -> Check:
    if p.which("terminal-notifier"):
        return Check("notifications", OK, "clicking one opens that session")
    if not p.which("osascript"):  # not macOS
        return Check("notifications", INFO, "desktop notifications are macOS only for now")
    return Check(
        "notifications",
        INFO,
        "optional: with terminal-notifier, a click on a notification opens that session",
        install_hint("terminal-notifier", p),
    )


def check_gh(p: Probe) -> Check:
    if paths.setting("GH_POLL", "900") == "0":
        return Check("GitHub", INFO, "notifications turned off (CORRAL_GH_POLL=0)")
    if not p.which("gh"):
        return Check(
            "GitHub",
            INFO,
            "optional; install gh for review requests and comments in corral",
            install_hint("gh", p),
        )
    code, _ = p.run("gh", "auth", "status")
    if code != 0:
        return Check(
            "GitHub", WARN, "gh is installed but not logged in, so notifications stay off", "gh auth login"
        )
    return Check("GitHub", OK, "gh is logged in; notifications on")


def check_plugin(p: Probe) -> Check:
    if not p.which("claude"):
        return Check("plugin", WARN, "can't check without the `claude` command")
    code, out = p.run("claude", "plugin", "list")
    if code != 0:
        return Check("plugin", WARN, "couldn't list Claude Code plugins")
    blocks = re.split(r"\n\s*❯\s*", "\n" + out)
    mine = next((b for b in blocks if b.strip().startswith("corral@")), "")
    old = next((b for b in blocks if b.strip().startswith("agent-multiplexer@")), "")
    setup = "corral plugin install"
    if not mine:
        hint = " (the old agent-multiplexer plugin is still installed)" if old else ""
        return Check(
            "plugin", WARN, f"the corral plugin isn't installed{hint}; no 'asks permission' status", setup
        )
    if "enabled" not in mine or "disabled" in mine or "failed" in mine:
        return Check(
            "plugin",
            WARN,
            "the corral plugin is installed but not enabled",
            "claude plugin enable corral@corral",
        )
    if old:
        return Check(
            "plugin", WARN, "the old agent-multiplexer plugin is still installed",
            "corral plugin install  (removes the old one)",
        )  # fmt: skip
    return Check("plugin", OK, "corral@corral enabled")


def check_hooks(p: Probe) -> Check:
    newest = max(
        (t for t in (p.newest_mtime(paths.EVENTS_DIR), p.newest_mtime(paths.LEGACY_EVENTS_DIR)) if t),
        default=None,
    )
    if newest is None:
        return Check(
            "hooks",
            INFO,
            "no session has reported yet; sessions started before the plugin was installed never will",
            "restart a Claude session (or start a new one with n)",
        )
    age_h = (p.now - newest) / 3600
    if age_h > 24:
        return Check("hooks", WARN, f"the last hook event is {age_h:.0f}h old; hooks may not be running")
    return Check("hooks", OK, "sessions are reporting their status")


def check_terminal(p: Probe) -> Check:
    """Alt keys need the terminal to send Option as Alt/Meta. Ghostty can be checked for real."""
    term = p.env.get("TERM_PROGRAM", "")
    if term == "tmux" and p.which("tmux"):
        _, out = p.run("tmux", "display-message", "-p", "#{client_termname}")
        term = out.strip()
    if "ghostty" in term.lower():
        configs = [
            p.home / ".config/ghostty/config",
            p.home / "Library/Application Support/com.mitchellh.ghostty/config",
        ]
        text = "\n".join(t for t in (p.read(c) for c in configs) if t)
        if re.search(r"^\s*macos-option-as-alt\s*=\s*(true|left|right)\b", text, re.M):
            return Check("terminal", OK, "Ghostty sends Option as Alt")
        return Check(
            "terminal",
            WARN,
            "Ghostty doesn't send Option as Alt, so the Alt+… keys won't reach corral",
            "add `macos-option-as-alt = left` to your Ghostty config",
        )
    shown = term or "unknown terminal"
    return Check("terminal", INFO, f"{shown}: make sure Option/Alt is sent as Meta for the Alt+… keys")


def check_settings(p: Probe) -> Check:
    if not paths.SETTING_ERRORS:
        return Check("settings", OK, "all CORRAL_* settings parse")
    bad = ", ".join(f"{n}={v!r} (using {d})" for n, v, d in paths.SETTING_ERRORS)
    return Check("settings", WARN, f"not a number: {bad}", "fix the value in your shell config")


def check_keys(p: Probe) -> Check:
    shown = str(paths.KEYS_FILE).replace(str(p.home), "~")
    custom = keys.load()
    if custom.problems:
        return Check("keys", WARN, f"{shown}: " + "; ".join(custom.problems), "fix it in that file")
    if custom.sidebar == keys.KEYMAP and custom.globals == keys.GLOBAL_KEYS:
        return Check("keys", OK, "the default keys")
    return Check("keys", OK, f"your keys from {shown}")


def check_config(p: Probe) -> Check:
    shown = str(paths.CONFIG_FILE).replace(str(p.home), "~")
    problems = config.load().problems
    if problems:
        return Check("config", WARN, f"{shown}: " + "; ".join(problems), "fix it in that file")
    return Check("config", OK, f"{shown}" if paths.CONFIG_FILE.exists() else "the default settings")


def check_review(p: Probe) -> Check:
    """TOAGENT: comments must never be committed: corral's plugin stops the agent's commits; a
    git pre-commit hook in each repo with comments stops everyone's."""
    from . import store

    guarded = store.load().get("guarded") or {}
    home = str(p.home)
    missing = {repo.replace(home, "~", 1): why for repo, why in guarded.items() if why != "installed"}
    if not missing:
        n = len(guarded)
        where = f"in {n} repo{'s' * (n != 1)}" if n else "in each repo that gets some"
        return Check("review guard", OK, f"TOAGENT: comments can't be committed ({where})")
    listed = "; ".join(f"{repo}: {why.removeprefix('not installed: ')}" for repo, why in missing.items())
    return Check(
        "review guard",
        WARN,
        f"your own commits aren't checked for TOAGENT: comments in {listed}. The agent's are.",
        "add a pre-commit check there that rejects staged lines containing the marker",
    )


def check_state(p: Probe) -> Check:
    if p.writable(paths.STATE_DIR):
        return Check("state folder", OK, str(paths.STATE_DIR).replace(str(p.home), "~"))
    return Check(
        "state folder",
        FAIL,
        f"can't write to {paths.STATE_DIR}",
        "check its permissions, or set CORRAL_STATE",
    )


CHECKS = [
    check_tmux, check_claude, check_jq, check_plugin, check_hooks,
    check_terminal, check_settings, check_keys, check_config, check_review, check_state, check_fzf, check_gh, check_notifier,
]  # fmt: skip


def status_problems(checks: list[Check]) -> list[str]:
    """What, among these checks, keeps the sidebar from knowing who asks permission. Only
    known problems: a check that couldn't tell isn't one."""
    out = []
    for c in checks:
        if c.name == "jq" and c.status == FAIL:
            out.append("jq missing")
        elif c.name == "plugin" and "isn't installed" in c.detail:
            out.append("no plugin")
        elif c.name == "plugin" and "not enabled" in c.detail:
            out.append("plugin off")
    return out


def run_checks(p: Probe | None = None) -> list[Check]:
    p = p or Probe()
    out = []
    for check in CHECKS:
        try:
            out.append(check(p))
        except Exception as e:  # a broken check must not hide the others
            out.append(Check(check.__name__.removeprefix("check_"), WARN, f"check crashed: {e}"))
    return out


MARK = {OK: ("✓", "32"), WARN: ("!", "33"), FAIL: ("✗", "31"), INFO: ("·", "2")}


def render(checks: list[Check], color: bool = True) -> str:
    def paint(text: str, code: str) -> str:
        return f"\033[{code}m{text}\033[0m" if color else text

    lines = ["🐓 corral doctor", ""]
    width = max(len(c.name) for c in checks)
    for c in checks:
        mark, code = MARK[c.status]
        lines.append(f"  {paint(mark, code)} {c.name:<{width}}  {c.detail}")
        if c.fix and c.status != OK:
            lines.append(f"    {'':<{width}}  {paint('→ ' + c.fix, '36')}")
    fails = sum(c.status == FAIL for c in checks)
    warns = sum(c.status == WARN for c in checks)
    lines.append("")
    if fails:
        lines.append(paint(f"{fails} problem{'s' * (fails != 1)} to fix before corral can work.", "31"))
    elif warns:
        lines.append(paint(f"corral works; {warns} thing{'s' * (warns != 1)} could be better.", "33"))
    else:
        lines.append(paint("All good. Happy herding! 🐓", "32"))
    return "\n".join(lines)


def sanitize(text: str, home: str, user: str) -> str:
    """Your home folder becomes ~ and your username <user>: safe to paste publicly."""
    text = text.replace(home, "~") if home else text
    return text.replace(user, "<user>") if user and len(user) > 1 else text


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def report(checks: list[Check], facts: dict[str, str], sessions: dict[str, int], home: str, user: str) -> str:
    """A markdown report for a GitHub issue: versions, every check, session counts. No session
    names, folders or transcript content; home folder and username removed."""
    marks = {OK: "✓", WARN: "!", FAIL: "✗", INFO: "·"}
    n = sum(sessions.values())
    counts = ", ".join(f"{state} {k}" for state, k in sessions.items() if k)
    lines = [
        "<details><summary>corral doctor --report</summary>",
        "",
        "| | |",
        "| --- | --- |",
        *(f"| {k} | {v} |" for k, v in facts.items()),
        "",
        "| check | result | fix |",
        "| --- | --- | --- |",
        *(f"| {marks[c.status]} {c.name} | {_cell(c.detail)} | {_cell(c.fix)} |" for c in checks),
        "",
        f"sessions: {n}" + (f" ({counts})" if counts else ""),
        "",
        "</details>",
    ]
    return sanitize("\n".join(lines), home, user)


def _facts() -> dict[str, str]:
    import platform
    from importlib.metadata import PackageNotFoundError, version

    try:
        mine = version("corral-agents")
    except PackageNotFoundError:
        mine = "unknown"
    tmux = (
        subprocess.run(["tmux", "-V"], capture_output=True, text=True).stdout.strip()
        if shutil.which("tmux")
        else "missing"
    )
    mac = platform.mac_ver()[0]
    return {
        "corral": mine,
        "python": platform.python_version(),
        "os": f"macOS {mac}" if mac else f"{platform.system()} {platform.release()}",
        "tmux": tmux or "unknown",
        "terminal": os.environ.get("TERM_PROGRAM") or os.environ.get("TERM") or "unknown",
    }


def _session_counts() -> dict[str, int]:
    if not shutil.which("tmux"):
        return {}
    from . import core

    counts: dict[str, int] = {}
    for s in core.snapshot().sessions:
        counts[s.state] = counts.get(s.state, 0) + 1
    return counts


def main(argv: list[str] | None = None) -> int:
    checks = run_checks()
    if argv and "--report" in argv:
        home = os.path.expanduser("~")
        print(report(checks, _facts(), _session_counts(), home, os.path.basename(home)))
        print("\nPaste the lines above into your issue. They hold no session names, folders or transcripts.")
        return 0
    print(render(checks, color=sys.stdout.isatty()))
    return 1 if any(c.status == FAIL for c in checks) else 0
