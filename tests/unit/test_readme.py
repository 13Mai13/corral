"""The README is also the PyPI project page, where relative paths don't resolve."""

import re
from pathlib import Path

README = Path(__file__).resolve().parents[2] / "README.md"


def test_every_readme_image_and_link_works_on_pypi():
    targets = re.findall(r"\]\(([^)\s]+)\)", README.read_text(encoding="utf-8"))
    relative = [t for t in targets if not t.startswith(("https://", "http://", "#", "mailto:"))]
    assert relative == [], f"use absolute GitHub URLs: {relative}"


def test_every_action_you_can_rebind_is_listed():
    from corral import keys

    section = README.read_text(encoding="utf-8").split("### Your own keys")[1].split("\n## ")[0]
    listed = set(re.findall(r"`([a-z_-]+)`", section))
    missing = (set(keys.KEYMAP.values()) | set(keys.GLOBAL_KEYS.values())) - listed
    assert not missing, f"add these to 'Your own keys' in the README: {sorted(missing)}"


def test_the_data_section_names_every_file_corral_reads_or_writes():
    section = (
        README.read_text(encoding="utf-8")
        .split("### What corral reads, stores and sends")[1]
        .split("\n## ")[0]
    )
    for name in ("sessions/", "projects/", "history.jsonl", "keys.toml", "config.toml", "ui.json", "events/",
                 "crash.log", "debug.jsonl", "gh api notifications", "capture"):  # fmt: skip
        assert name in section, f"say what corral does with {name}"
