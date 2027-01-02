"""GitHub notifications that need you: review requests, comments and mentions.

Fetched with the `gh` CLI the user is already logged in with, so corral never
handles tokens. If `gh` is missing or logged out, everything here quietly does nothing.

The parsing and bookkeeping are pure functions, so they can be tested without GitHub.
"""

import fnmatch
import json
import os
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from . import paths

# GitHub's `reason` values worth interrupting you for. ("subscribed", "ci_activity",
# "state_change"… are noise here.)
REASONS = {
    "review_requested": "review",
    "comment": "comment",
    "mention": "mention",
    "team_mention": "mention",
    "author": "on yours",
}

POLL_SECONDS = paths.number_setting("GH_POLL", "900", int)  # 0 turns the feature off
REPO_FILTER = [p.strip() for p in paths.setting("GH_REPOS").split(",") if p.strip()]
MARK_READ = paths.setting("GH_MARK_READ") not in ("", "0", "false", "no")


@dataclass
class Item:
    id: str
    reason: str  # GitHub's reason, e.g. "review_requested"
    repo: str  # "owner/name"
    kind: str  # "PullRequest", "Issue", …
    number: str  # "12", or "" when the subject has no number
    title: str
    url: str  # web URL to open
    updated_at: str  # ISO timestamp; changes when there is new activity

    @property
    def key(self) -> str:
        """One item *version*: new activity on the same thread is a new key."""
        return f"{self.id}@{self.updated_at}"

    @property
    def label(self) -> str:
        return REASONS.get(self.reason, self.reason)

    @property
    def ref(self) -> str:
        name = self.repo.split("/", 1)[-1]
        return f"{name}#{self.number}" if self.number else name


def web_url(api_url: str | None, repo: str) -> tuple[str, str]:
    """(web URL, number) for a notification subject's API URL.

    `…/repos/o/r/pulls/12` → `https://github.com/o/r/pull/12`; issues, commits and
    releases map the same way. Anything else falls back to the repo page."""
    m = re.match(
        r"https://api\.github\.com/repos/([^/]+/[^/]+)/(pulls|issues|commits)/([^/?#]+)", api_url or ""
    )
    if m:
        full, kind, ident = m.groups()
        path = {"pulls": "pull", "issues": "issues", "commits": "commit"}[kind]
        return f"https://github.com/{full}/{path}/{ident}", ident if kind != "commits" else ""
    return f"https://github.com/{repo}", ""


def parse(raw: list) -> list[Item]:
    """Notifications JSON (from `GET /notifications`) → the items worth showing, newest first."""
    out = []
    for n in raw if isinstance(raw, list) else []:
        if not isinstance(n, dict) or n.get("reason") not in REASONS:
            continue
        repo = (n.get("repository") or {}).get("full_name") or ""
        subject = n.get("subject") or {}
        url, number = web_url(subject.get("url"), repo)
        out.append(
            Item(
                id=str(n.get("id") or ""),
                reason=n["reason"],
                repo=repo,
                kind=subject.get("type") or "",
                number=number,
                title=" ".join(str(subject.get("title") or "").split()),
                url=url,
                updated_at=str(n.get("updated_at") or ""),
            )
        )
    out.sort(key=lambda i: i.updated_at, reverse=True)
    return out


def wanted(item: Item, repo_filter: list[str]) -> bool:
    """Repo filter like `13Mai13/corral,my-org/*`; empty means every repo."""
    return not repo_filter or any(fnmatch.fnmatch(item.repo, p) for p in repo_filter)


def pending(items: list[Item], opened: dict[str, str]) -> list[Item]:
    """Items you haven't opened from corral since their latest activity."""
    return [i for i in items if opened.get(i.id) != i.updated_at]


def to_notify(items: list[Item], notified: set[str]) -> list[Item]:
    """Items not announced yet (by id and activity time), so restarts don't repeat."""
    return [i for i in items if i.key not in notified]


def summary(new: list[Item]) -> tuple[str, str]:
    """(title, text) for one desktop notification about `new` items."""
    if len(new) == 1:
        i = new[0]
        return f"GitHub · {i.label}", f"{i.ref}: {i.title}"
    reviews = sum(i.reason == "review_requested" for i in new)
    extra = f" ({reviews} review request{'s' * (reviews != 1)})" if reviews else ""
    return "GitHub", f"{len(new)} new notifications{extra}"


def ago_iso(ts: str, now: float) -> str:
    from .sessions import ago

    try:
        return ago(datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp(), now)
    except ValueError:
        return ""


# ---- talking to GitHub ----------------------------------------------------------------


def available() -> bool:
    return bool(POLL_SECONDS) and shutil.which("gh") is not None


def fetch() -> list[Item] | None:
    """Unread notifications that need you, or None when gh is unavailable or fails."""
    if not available():
        return None
    try:
        res = subprocess.run(
            ["gh", "api", "notifications?per_page=50"], capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if res.returncode != 0:
        return None
    try:
        raw = json.loads(res.stdout or "[]")
    except ValueError:
        return None
    return [i for i in parse(raw) if wanted(i, REPO_FILTER)]


def mark_read(item: Item) -> None:
    if MARK_READ and shutil.which("gh"):
        subprocess.run(
            ["gh", "api", "-X", "PATCH", f"notifications/threads/{item.id}"],
            capture_output=True,
            timeout=30,
        )


def open_in_browser(url: str) -> None:
    opener = "open" if shutil.which("open") and os.uname().sysname == "Darwin" else "xdg-open"
    subprocess.Popen([opener, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def to_dicts(items: list[Item]) -> list[dict]:
    return [asdict(i) for i in items]


def from_dicts(rows: list) -> list[Item]:
    fields = Item.__dataclass_fields__
    return [Item(**{k: str(r.get(k, "")) for k in fields}) for r in rows or [] if isinstance(r, dict)]


_REMOTE = re.compile(r"github\.com[:/]+([^/\s]+/[^/\s]+?)(?:\.git)?/?$", re.I)


def find_clone(repo: str, dirs: list[str]) -> str:
    """A local clone of `owner/name` among `dirs` (matched on its git remotes), or ""."""
    want = repo.lower()
    for d in dirs:
        try:
            config = Path(d, ".git", "config").read_text(encoding="utf-8")
        except OSError:
            continue
        for line in config.splitlines():
            key, _, value = line.strip().partition("=")
            if key.strip() == "url":
                m = _REMOTE.search(value.strip())
                if m and m.group(1).lower() == want:
                    return d
    return ""


# Review styles: what a review session focuses on. A file in ~/.config/corral/prompts/
# (<style>.md) replaces the built-in one of that name, or adds a style. Only the focus: the
# rules (drafts, never posting) are corral's and always come last.
BUILT_IN_STYLES = {
    "review": "Give me a summary and the problems you see.",
    "quick": "Give me a short summary and only the problems that would block merging.",
    "deep": "Go through it carefully: correctness, edge cases, error handling, naming, tests. "
    "Give me a summary, then every problem you find, most serious first.",
    "security": "Look for security problems only: injection, authentication and authorization, "
    "secrets, unsafe input, data exposure. Say how each could be exploited.",
    "tests": "Look at the tests: what the change does that isn't tested, tests that can't fail, "
    "and what to test next.",
}


def review_styles(folder=None) -> dict[str, str]:
    """Style name → what to focus on: the built-in ones, replaced or added to by your files."""
    from pathlib import Path

    from . import paths

    folder = Path(folder) if folder else paths.CONFIG_DIR / "prompts"
    styles = dict(BUILT_IN_STYLES)
    for f in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        try:
            text = f.read_text().strip()
        except (OSError, UnicodeDecodeError):
            continue
        if text:
            styles[f.stem] = text
    return styles


def session_prompt(item: Item, style: str = "") -> str:
    """Claude's first message for a session started from a notification. `style`: what a
    review focuses on (see review_styles); the rules after it are always corral's."""
    is_pr = item.kind == "PullRequest"
    read = (
        f"`gh pr view {item.number} --comments` and `gh pr diff {item.number}`"
        if is_pr
        else f"`gh issue view {item.number} --comments`"
    )
    focus = style or BUILT_IN_STYLES["review"]
    if item.reason == "review_requested" and is_pr:
        from . import drafts

        where = drafts.path(item.repo, item.number)
        return (
            f"I've been asked to review {item.url}. Read it with {read}. {focus} "
            f"Write the review comments you'd post as drafts in {where}: "
            "one per heading, `## path:line` (a line in the PR's new version of the file) or "
            "`## general`, then the comment. I'll edit and approve them in corral, which posts them. "
            "Never post, comment, approve or request changes on GitHub yourself."
        )
    if item.reason == "review_requested":
        return (
            f"I've been asked to review {item.url}. Read it with {read}. {focus} "
            "Don't post anything to GitHub without asking me."
        )
    return (
        f"There's new activity on {item.url} ({item.title}). Read it with {read} and tell me "
        "what's being asked. Propose changes, but don't push, comment or approve without asking me."
    )


def issue_prompt(repo: str, number: str, title: str, url: str) -> str:
    """Claude's first message for a session started on an issue (i in the sidebar)."""
    return (
        f"Let's work on {url} ({title}). Read it with `gh issue view {number} -R {repo} --comments`, "
        "then tell me your plan before changing anything. "
        "Never push, comment, close or open a pull request without asking me."
    )
