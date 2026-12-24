"""Turn crashes into a short message plus a log file, instead of a wall of traceback."""

import contextlib
import sys
import time
import traceback
from collections.abc import Callable

from . import paths

CRASH_LOG = paths.STATE_DIR / "crash.log"
ISSUES = "https://github.com/13Mai13/corral/issues"


def log_crash(error: BaseException, where: str) -> str:
    """Append the traceback to the crash log; returns the log path (or "" if it can't be written)."""
    try:
        CRASH_LOG.parent.mkdir(parents=True, exist_ok=True)
        with CRASH_LOG.open("a", encoding="utf-8") as f:
            f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} · {where}\n")
            f.write("".join(traceback.format_exception(error)))
        return str(CRASH_LOG)
    except OSError:
        return ""


def explain(error: BaseException, where: str, log: str) -> str:
    lines = [f"🐓 {where} hit an unexpected error: {type(error).__name__}: {error}"]
    if log:
        lines.append(f"   The details are in {log}")
    lines.append("   `corral doctor` checks for common causes.")
    lines.append(f"   If it keeps happening, please open an issue: {ISSUES}")
    return "\n".join(lines)


def run(main: Callable[[], int | None], where: str, pause: bool = False) -> int:
    """Run an entry point; on an unexpected error, log it and print a short explanation.

    `pause` waits for Enter before exiting (for popups, which close as soon as they exit)."""
    try:
        return main() or 0
    except KeyboardInterrupt:
        return 130
    except SystemExit:
        raise
    except Exception as e:
        print("\n" + explain(e, where, log_crash(e, where)), file=sys.stderr)
        if pause and sys.stdin.isatty():
            with contextlib.suppress(EOFError, KeyboardInterrupt):
                input("\nPress Enter to close.")
        return 1
