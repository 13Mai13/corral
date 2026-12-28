"""Changelog entries, one per file in changes/, so pull requests never conflict over
CHANGELOG.md. A release folds them into the version's section.

    uv run python scripts/changelog.py check            # are the change files named right?
    uv run python scripts/changelog.py preview          # what the next release will say
    uv run python scripts/changelog.py release 0.3.0    # write it into CHANGELOG.md

A change file is `changes/<anything>.<section>.md`, section one of added, changed, fixed,
removed, security. It holds the entry: one line, like the ones in CHANGELOG.md.
"""

import datetime
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECTIONS = ["Added", "Changed", "Removed", "Fixed", "Security"]  # Keep a Changelog order
NAME = re.compile(r"[^.]+\.(added|changed|fixed|removed|security)\.md")
HEAD = "## [Unreleased]"


def problems(folder: Path) -> list[str]:
    files = sorted(p for p in folder.iterdir() if p.name != "README.md") if folder.is_dir() else []
    want = "<anything>.<" + "|".join(s.lower() for s in sorted(SECTIONS)) + ">.md"
    return [f"changes/{p.name}: name it {want}" for p in files if not NAME.fullmatch(p.name)]


def _split(text: str) -> tuple[str, str, str]:
    """(before the Unreleased section's body, its body, the rest from the next version on)."""
    start = text.index(HEAD) + len(HEAD)
    nxt = text.find("\n## [", start)
    end = len(text) if nxt < 0 else nxt + 1
    return text[:start], text[start:end], text[end:]


def unreleased(text: str, folder: Path) -> dict[str, list[str]]:
    """Section → entries: what CHANGELOG.md has under Unreleased, then the change files."""
    out: dict[str, list[str]] = {}
    section = None
    for line in _split(text)[1].splitlines():
        if line.startswith("### "):
            section = line[4:].strip()
        elif line.startswith("- ") and section:
            out.setdefault(section, []).append(line)
        elif line.strip() and section and out.get(section):  # a wrapped entry goes on
            out[section][-1] += "\n" + line
    for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        m = NAME.fullmatch(path.name)
        if m:
            entry = path.read_text().strip()
            entry = entry if entry.startswith("- ") else "- " + entry
            out.setdefault(m[1].capitalize(), []).append(entry)
    order = SECTIONS + sorted(set(out) - set(SECTIONS))
    return {s: out[s] for s in order if s in out}


def release(text: str, folder: Path, version: str, date: str) -> str:
    """CHANGELOG.md with Unreleased (and the change files) turned into `## [version] - date`."""
    before, _, rest = _split(text)
    body = "".join(
        f"### {s}\n\n" + "\n".join(entries) + "\n\n" for s, entries in unreleased(text, folder).items()
    )
    return f"{before}\n\n## [{version}] - {date}\n\n{body}{rest}"


def main(argv: list[str]) -> int:
    folder, path = ROOT / "changes", ROOT / "CHANGELOG.md"
    bad = problems(folder)
    for p in bad:
        print(p, file=sys.stderr)
    if bad or not argv or argv[0] == "check":
        return 1 if bad else 0
    if argv[0] == "preview":
        for section, entries in unreleased(path.read_text(), folder).items():
            print(f"### {section}\n\n" + "\n".join(entries) + "\n")
        return 0
    if argv[0] == "release" and len(argv) == 2:
        path.write_text(release(path.read_text(), folder, argv[1], datetime.date.today().isoformat()))
        for p in folder.glob("*.md"):
            if NAME.fullmatch(p.name):
                p.unlink()
        print(f"CHANGELOG.md: [{argv[1]}] written; change files removed")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
