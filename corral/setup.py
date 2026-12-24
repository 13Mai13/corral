"""First-run setup: check what corral needs, fix what can be fixed (asking first), show the keys.

Runs by itself the first time `corral` starts on a machine with no corral state, and any
time with `corral setup`. Every change it makes is asked for; Enter takes the default.
"""

import sys
from collections.abc import Callable
from pathlib import Path

from . import doctor, paths, plugin

MARKER = paths.STATE_DIR / "setup-done"
GHOSTTY_LINE = "macos-option-as-alt = left"

TOUR = """\
  The keys (all single presses in the sidebar):
    j k        move              Space / Enter   open on the stage
    n          new session       u               recover a closed one
    Tab        next one that needs you           ?               every key
  From anywhere:  Alt+Space  sidebar ⇄ stage    Alt+Tab  next that needs you"""


class Wizard:
    def __init__(
        self,
        probe: doctor.Probe | None = None,
        ask: Callable[[str], str] = input,
        say: Callable[[str], None] = print,
    ) -> None:
        self.p = probe or doctor.Probe()
        self.ask, self.say = ask, say

    def yes(self, question: str, default: bool = True) -> bool:
        hint = "[Y/n]" if default else "[y/N]"
        try:
            answer = self.ask(f"{question} {hint} ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return False
        return default if not answer else answer.startswith("y")

    # ---- steps --------------------------------------------------------------------------

    def install_missing(self, checks: list[doctor.Check]) -> None:
        """Offer one `brew install` for missing tools (required ones first, then optional)."""
        names = {"tmux": "tmux", "jq": "jq", "fzf": "fzf", "GitHub": "gh"}
        missing = [
            names[c.name] for c in checks
            if c.name in names and c.status in (doctor.FAIL, doctor.INFO) and c.fix.startswith("brew install")
        ]  # fmt: skip
        if not missing or not self.p.which("brew"):
            return
        optional = [m for m in missing if m in ("fzf", "gh")]
        label = ", ".join(f"{m} (optional)" if m in optional else m for m in missing)
        if self.yes(f"\n  Install {label} with Homebrew?"):
            code, out = self.p.run("brew", "install", *missing, timeout=900)
            self.say("  ✓ installed" if code == 0 else f"  ✗ brew failed:\n{out[-800:]}")

    def setup_plugin(self, checks: list[doctor.Check]) -> None:
        c = next((c for c in checks if c.name == "plugin"), None)
        if c is None or c.status == doctor.OK or not self.p.which("claude"):
            return
        self.say("\n  The Claude Code plugin is what shows you when a session asks for permission.")
        if self.yes("  Install it now?"):
            plugin.install(self.p.run)

    def setup_terminal(self, checks: list[doctor.Check]) -> None:
        c = next((c for c in checks if c.name == "terminal"), None)
        if c is None or c.status != doctor.WARN or "Ghostty" not in c.detail:
            return
        config = self.ghostty_config()
        self.say("\n  Ghostty doesn't send Option as Alt, so corral's Alt+… keys won't work.")
        if self.yes(f"  Add `{GHOSTTY_LINE}` to {str(config).replace(str(self.p.home), '~')}?"):
            config.parent.mkdir(parents=True, exist_ok=True)
            with config.open("a", encoding="utf-8") as f:
                f.write(
                    f"\n# corral: left Option works as Alt (right Option still types € @ …)\n{GHOSTTY_LINE}\n"
                )
            self.say("  ✓ added. Restart Ghostty (or reload its config) to apply.")

    def ghostty_config(self) -> Path:
        candidates = [
            self.p.home / ".config/ghostty/config",
            self.p.home / "Library/Application Support/com.mitchellh.ghostty/config",
        ]
        return next((c for c in candidates if c.exists()), candidates[0])

    # ---- the whole thing ----------------------------------------------------------------

    def run(self) -> bool:
        """True when corral can start afterwards."""
        self.say("🐓 Welcome to corral! Let's check your setup.\n")
        checks = doctor.run_checks(self.p)
        self.say(doctor.render(checks, color=sys.stdout.isatty()).split("\n\n", 1)[1].rsplit("\n\n", 1)[0])
        self.install_missing(checks)
        self.setup_plugin(checks)
        self.setup_terminal(checks)
        after = doctor.run_checks(self.p)
        blocking = [c for c in after if c.status == doctor.FAIL]
        if blocking:
            self.say("\n  Still needed before corral can start:")
            for c in blocking:
                self.say(f"    ✗ {c.name}: {c.detail}" + (f"\n      → {c.fix}" if c.fix else ""))
            self.say("  Fix those, then run `corral` again (or `corral setup`).")
            return False
        self.say("\n" + TOUR)
        self.say("\n  That's it. In the sidebar, press n to start your first session. Happy herding! 🐓")
        try:
            MARKER.parent.mkdir(parents=True, exist_ok=True)
            MARKER.write_text("1")
        except OSError:
            pass
        return True


def first_run() -> bool:
    """Only for genuinely new machines: no corral state at all, and a person at the keyboard."""
    return (
        not MARKER.exists()
        and not paths.UI_FILE.exists()
        and not paths.LEGACY_STATE_DIR.exists()
        and sys.stdin.isatty()
    )


def main(argv: list[str] | None = None) -> int:
    return 0 if Wizard().run() else 1
