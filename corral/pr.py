"""A PR's shape before its diff (pure): changed lines by kind of file, so human attention goes to
the source, not to a lockfile or the agent's notes, and the files grouped the same way."""

import fnmatch
import os
from dataclasses import dataclass

# Most attention first: the order of the totals and of the file groups.
KINDS = ["source", "tests", "config", "docs", "agent notes", "generated"]

AGENT_NOTES = [
    "CLAUDE.md",
    "AGENTS.md",
    "GEMINI.md",
    ".cursorrules",
    ".claude/*",
    ".cursor/*",
    ".github/copilot-instructions.md",
]
GENERATED = [
    "*.lock", "package-lock.json", "pnpm-lock.yaml", "go.sum", "*_pb2.py", "*_pb2.pyi", "*.pb.go", "*.min.js",
    "*.snap", "*/__snapshots__/*", "*/generated/*", "generated/*", "gen/*", "*/gen/*", "dist/*", "*.svg",
]  # fmt: skip
TESTS = ["tests/*", "*/tests/*", "test/*", "*/test/*", "spec/*", "*/spec/*", "test_*.py", "*_test.py",
         "*_test.go", "*.test.*", "*.spec.*", "*_spec.rb", "conftest.py"]  # fmt: skip
CONFIG = [".github/*", "*.toml", "*.yml", "*.yaml", "*.ini", "*.cfg", "Dockerfile", "*.dockerfile", "Makefile",
          ".*rc", ".gitignore", ".editorconfig", "*.config.js", "*.config.ts", "tsconfig*.json"]  # fmt: skip
DOCS = ["*.md", "*.rst", "*.txt", "docs/*", "*/docs/*", "LICENSE*"]


@dataclass
class ChangedFile:
    path: str
    additions: int
    deletions: int


def _matches(path: str, patterns: list[str]) -> bool:
    name = os.path.basename(path)
    return any(fnmatch.fnmatch(path, p) or fnmatch.fnmatch(name, p) for p in patterns)


def kind_of(path: str) -> str:
    """source, tests, config, docs, agent notes or generated (checked in that reverse order of
    specificity: a generated or agent file is never counted as source or docs)."""
    for kind, patterns in (("agent notes", AGENT_NOTES), ("generated", GENERATED), ("tests", TESTS),
                           ("config", CONFIG), ("docs", DOCS)):  # fmt: skip
        if _matches(path, patterns):
            return kind
    return "source"


def totals(files: list[ChangedFile]) -> list[tuple[str, int, int, int]]:
    """(kind, files, +lines, -lines) for each kind present, most attention first."""
    out = []
    for kind in KINDS:
        mine = [f for f in files if kind_of(f.path) == kind]
        if mine:
            out.append((kind, len(mine), sum(f.additions for f in mine), sum(f.deletions for f in mine)))
    return out


def overview(repo: str, number: str, title: str, files: list[ChangedFile]) -> str:
    """The text of the overview: the PR, its shape by kind, then its files by kind."""
    lines = [f"{repo}#{number}  {title}", ""]
    for kind, n, plus, minus in totals(files):
        lines.append(f"{kind:<13}{n:>3} {'files' if n != 1 else 'file':<5}{f'+{plus}':>7}{f'-{minus}':>7}")
    for kind in KINDS:
        mine = sorted(
            (f for f in files if kind_of(f.path) == kind), key=lambda f: -(f.additions + f.deletions)
        )
        if mine:
            lines += ["", f"── {kind} " + "─" * max(40 - len(kind), 3)]
            lines += [f"{f'+{f.additions}':>6}{f'-{f.deletions}':>6}  {f.path}" for f in mine]
    return "\n".join(lines)


def fetch(repo: str, number: str) -> tuple[str, list[ChangedFile]] | None:
    """(title, changed files) from GitHub through `gh`, or None if it can't be had."""
    import json
    import subprocess

    try:
        res = subprocess.run(
            ["gh", "pr", "view", number, "-R", repo, "--json", "title,files"],
            capture_output=True, text=True, timeout=30,
        )  # fmt: skip
        data = json.loads(res.stdout) if res.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    files = [
        ChangedFile(f.get("path", ""), int(f.get("additions") or 0), int(f.get("deletions") or 0))
        for f in data.get("files") or []
    ]
    return data.get("title", ""), files
