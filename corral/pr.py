"""A PR's shape before its diff (pure): changed lines by kind of file, so human attention goes to
the source, not to a lockfile or the agent's notes, and the files grouped the same way."""

import fnmatch
import os
import re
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


def shape(files: list[ChangedFile]) -> str:
    """Changed lines by kind of file, one line per kind, most attention first."""
    return "\n".join(
        f"{kind:<13}{n:>3} {'files' if n != 1 else 'file':<5}{f'+{plus}':>7}{f'-{minus}':>7}"
        for kind, n, plus, minus in totals(files)
    )


def summary(repo: str, number: str, title: str, files: list[ChangedFile]) -> str:
    """The PR and its shape: changed lines by kind of file."""
    return f"{repo}#{number}  {title}\n\n" + shape(files)


def file_groups(files: list[ChangedFile]) -> str:
    """The files, grouped by kind (most attention first), biggest change first in each."""
    lines: list[str] = []
    for kind in KINDS:
        mine = sorted(
            (f for f in files if kind_of(f.path) == kind), key=lambda f: -(f.additions + f.deletions)
        )
        if mine:
            lines += ["", f"── {kind} " + "─" * max(40 - len(kind), 3)]
            lines += [f"{f'+{f.additions}':>6}{f'-{f.deletions}':>6}  {f.path}" for f in mine]
    return "\n".join(lines).lstrip("\n")


def overview(repo: str, number: str, title: str, files: list[ChangedFile]) -> str:
    """The PR's shape, then its files by kind."""
    return summary(repo, number, title, files) + "\n\n" + file_groups(files)


# ---- the agent's overview (on request; cached per head commit) --------------------------

MAX_DIFF = 200_000  # bytes of diff the agent reads; more is cut


def trim_diff(diff: str, max_bytes: int = MAX_DIFF) -> str:
    """The diff the agent reads: generated files left out (they're noise, and tokens), and cut
    if it's still too long. Says what it left out."""
    sections = re.split(r"(?m)^(?=diff --git )", diff)
    kept, skipped = [], []
    for section in sections:
        m = re.match(r"diff --git a/(\S+) b/", section)
        if m and kind_of(m[1]) == "generated":
            skipped.append(m[1])
        elif section:
            kept.append(section)
    text = "".join(kept)
    if skipped:
        text += f"\n(left out: {len(skipped)} generated file{'s' * (len(skipped) != 1)} ({', '.join(skipped[:10])}))\n"
    if len(text.encode()) > max_bytes:
        text = text.encode()[:max_bytes].decode(errors="ignore") + "\n(cut: the diff is longer than this)\n"
    return text


def explain_prompt(repo: str, number: str, title: str) -> str:
    return (
        f'Give a structural overview of pull request {repo}#{number} "{title}". Its diff follows.\n'
        "In at most 25 short lines, for a reviewer about to read it: what it changes and why (as far as "
        "the diff shows), how it is put together (the main pieces and how they connect), where the risk is, "
        "and which files to read first, in order. This is an orientation, not a line-by-line review: "
        "don't nitpick style, and only mention a bug if it is obvious. Plain text, no preamble."
    )


# ---- the conversation: people, not bots ------------------------------------------------

BOTS = {"github-actions", "dependabot", "renovate", "codecov", "coderabbitai", "sonarcloud", "vercel",
        "netlify", "changeset-bot", "mergify", "copilot", "gemini-code-assist", "sourcery-ai"}  # fmt: skip
REVIEW_WORDS = {"APPROVED": "approved", "CHANGES_REQUESTED": "changes requested", "COMMENTED": "commented"}


@dataclass
class Message:
    author: str
    body: str
    at: str  # ISO time
    review: str = ""  # a review's state (APPROVED…); "" for a plain comment


def is_bot(login: str) -> bool:
    return login.endswith("[bot]") or login.lower() in BOTS


def conversation(messages: list[Message]) -> str:
    """The people's messages, oldest first; the bots' only counted (CI, coverage, previews…)."""
    said = [
        m for m in messages if m.body.strip() or m.review not in ("", "COMMENTED")
    ]  # (inline-only reviews)
    people = sorted((m for m in said if not is_bot(m.author)), key=lambda m: m.at)
    bots = sum(1 for m in said if is_bot(m.author))
    if not people and not bots:
        return "── conversation: none yet " + "─" * 24
    head = f"── conversation: {len(people)} from people · {bots} from bots, hidden "
    lines = [head + "─" * max(56 - len(head), 3)]
    for m in people:
        state = f" · {REVIEW_WORDS.get(m.review, m.review.lower())}" if m.review else ""
        lines += ["", f"  {m.author}{state}"]
        lines += [f"    {line}" for line in m.body.strip().splitlines()]
    return "\n".join(lines)


@dataclass
class PullRequest:
    title: str
    files: list[ChangedFile]
    messages: list[Message]
    head: str = ""  # the head commit: the agent's overview is cached per version of the PR


def fetch(repo: str, number: str) -> PullRequest | None:
    """The PR's title, changed files and conversation from GitHub through `gh` (one call), or
    None if it can't be had."""
    import json
    import subprocess

    try:
        res = subprocess.run(
            ["gh", "pr", "view", number, "-R", repo, "--json", "title,files,comments,reviews,headRefOid"],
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
    messages = [
        Message((c.get("author") or {}).get("login", ""), c.get("body") or "", c.get("createdAt") or "")
        for c in data.get("comments") or []
    ] + [
        Message(
            (r.get("author") or {}).get("login", ""),
            r.get("body") or "",
            r.get("submittedAt") or "",
            review=r.get("state") or "COMMENTED",
        )  # fmt: skip
        for r in data.get("reviews") or []
    ]
    return PullRequest(data.get("title", ""), files, messages, data.get("headRefOid") or "")


def _explained_path(repo: str, number: str, head: str):
    from . import paths

    return paths.STATE_DIR / "pr-overviews" / f"{repo.replace('/', '__')}#{number}@{head}.txt"


def cached_explanation(repo: str, number: str, head: str) -> str | None:
    """The agent's overview of this version of the PR, if it was asked for before."""
    try:
        return _explained_path(repo, number, head).read_text() if head else None
    except OSError:
        return None


def explain(repo: str, number: str, pull: PullRequest) -> str | None:
    """Ask the agent (CORRAL_AGENT_CMD -p) for a structural overview of the PR's diff, and cache
    it for this head commit. Costs a model call: only on request. None if it couldn't."""
    import shlex
    import subprocess

    from . import paths

    try:
        diff = subprocess.run(
            ["gh", "pr", "diff", number, "-R", repo], capture_output=True, text=True, timeout=60
        )
        if diff.returncode != 0:
            return None
        agent = shlex.split(paths.setting("AGENT_CMD", "claude"))
        res = subprocess.run(
            [*agent, "-p", explain_prompt(repo, number, pull.title)],
            input=trim_diff(diff.stdout), capture_output=True, text=True, timeout=600,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = res.stdout.strip()
    if res.returncode != 0 or not text:
        return None
    if pull.head:
        path = _explained_path(repo, number, pull.head)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return text


def explanation_section(text: str | None) -> str:
    if not text:
        return "── no agent overview yet: Ctrl-E in the GitHub list (or --explain) asks for one"
    return "── overview by the agent " + "─" * 32 + "\n" + text
