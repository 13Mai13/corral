"""Changelog entries live one per file in changes/, so pull requests never conflict over
CHANGELOG.md. A release folds them into a version section (scripts/changelog.py)."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("changelog", ROOT / "scripts" / "changelog.py")
changelog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(changelog)

BEFORE = """# Changelog

Intro.

## [Unreleased]

### Added

- **Old entry:** already in the file.

## [0.2.0] - 2026-12-25

### Added

- **Pins.**
"""


def fragments(tmp_path, **files):
    folder = tmp_path / "changes"
    folder.mkdir()
    for name, text in files.items():
        (folder / name.replace("__", ".")).write_text(text)
    return folder


def test_a_release_folds_unreleased_and_the_change_files_into_the_version(tmp_path):
    folder = fragments(
        tmp_path,
        queue__added__md="**Attention queue:** longest waiting first.\n",
        crash__fixed__md="- The sidebar no longer crashes on a closed pane.\n",
    )
    after = changelog.release(BEFORE, folder, "0.3.0", "2026-12-28")
    assert (
        after
        == """# Changelog

Intro.

## [Unreleased]

## [0.3.0] - 2026-12-28

### Added

- **Old entry:** already in the file.
- **Attention queue:** longest waiting first.

### Fixed

- The sidebar no longer crashes on a closed pane.

## [0.2.0] - 2026-12-25

### Added

- **Pins.**
"""
    )


def test_preview_shows_what_the_next_release_will_say(tmp_path):
    folder = fragments(tmp_path, a__security__md="Notifications are text.\n")
    assert changelog.unreleased(BEFORE, folder) == {
        "Added": ["- **Old entry:** already in the file."],
        "Security": ["- Notifications are text."],
    }


def test_change_files_are_named_for_a_known_section(tmp_path):
    folder = fragments(tmp_path, x__added__md="ok\n", y__new__md="?\n", notes__txt="?\n")
    assert changelog.problems(folder) == [
        "changes/notes.txt: name it <anything>.<added|changed|fixed|removed|security>.md",
        "changes/y.new.md: name it <anything>.<added|changed|fixed|removed|security>.md",
    ]


def test_the_change_files_in_this_repo_are_valid():
    assert changelog.problems(ROOT / "changes") == []
