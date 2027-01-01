"""Your open PRs at a glance: CI, reviews, draft, conflicts, and what changed since corral last
looked (for a notification). The state logic is pure; `fetch` asks `gh`."""

from dataclasses import dataclass


@dataclass
class MyPR:
    repo: str
    number: str
    title: str
    url: str
    draft: bool
    ci: str  # passing, failing, running, none
    review: str  # GitHub's reviewDecision: APPROVED, CHANGES_REQUESTED, REVIEW_REQUIRED or ""
    mergeable: str  # MERGEABLE, CONFLICTING, UNKNOWN

    @property
    def key(self) -> str:
        return f"{self.repo}#{self.number}"

    @property
    def state(self) -> str:
        """What a notification compares: CI and reviews."""
        return f"{self.ci}|{self.review}"


def ci_state(rollup: list) -> str:
    """failing if any check failed, else running if any is still going, else passing."""
    if not rollup:
        return "none"
    failed = {"FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE"}
    states = []
    for c in rollup:
        if c.get("__typename") == "StatusContext":
            states.append(
                {"SUCCESS": "ok", "PENDING": "run", "EXPECTED": "run"}.get(c.get("state", ""), "fail")
            )
        elif c.get("status") != "COMPLETED":
            states.append("run")
        else:
            states.append("fail" if c.get("conclusion") in failed else "ok")
    return "failing" if "fail" in states else "running" if "run" in states else "passing"


def row(p: MyPR) -> str:
    """One line, saying first what needs doing."""
    if p.ci == "failing":
        what = "❌ CI failing"
    elif p.mergeable == "CONFLICTING":
        what = "🔀 conflicts"
    elif p.review == "CHANGES_REQUESTED":
        what = "✋ changes requested"
    elif p.review == "APPROVED":
        what = "✅ approved"
    elif p.ci == "running":
        what = "⏳ CI running"
    elif p.draft:
        what = "📝 draft"
    else:
        what = "👀 waiting for review"
    return f"{what} · {p.key} {p.title}"


def short(p: MyPR) -> str:
    """`#12 ❌`: for a session's row, the PR of its branch and what needs doing."""
    return f"#{p.number} {row(p).split(' ', 1)[0]}"


def changes(before: dict[str, str], now: list[MyPR]) -> list[tuple[str, str]]:
    """(title, text) for each PR whose CI or review changed in a way you'd act on. A PR seen
    for the first time isn't news."""
    out = []
    for p in now:
        was = before.get(p.key)
        if was is None:
            continue
        was_ci, _, was_review = was.partition("|")
        if p.ci == "failing" and was_ci != "failing":
            out.append(("❌ CI failed", f"{p.key} {p.title}"))
        elif p.ci == "passing" and was_ci in ("failing", "running"):
            out.append(("✅ CI passed", f"{p.key} {p.title}"))
        if p.review != was_review and p.review == "APPROVED":
            out.append(("✅ Approved", f"{p.key} {p.title}"))
        elif p.review != was_review and p.review == "CHANGES_REQUESTED":
            out.append(("✋ Changes requested", f"{p.key} {p.title}"))
    return out


ORDER = ["❌", "🔀", "✋", "✅", "⏳", "📝", "👀"]  # what needs doing first


def _gh(*args: str):
    import json
    import subprocess

    res = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=30)
    return json.loads(res.stdout) if res.returncode == 0 and res.stdout.strip() else None


def _with_state(repo: str, found: dict) -> MyPR:
    number = str(found.get("number", ""))
    state = (
        _gh("pr", "view", number, "-R", repo, "--json", "statusCheckRollup,reviewDecision,mergeable") or {}
    )
    return MyPR(repo, number, found.get("title", ""), found.get("url", ""), bool(found.get("isDraft")),
                ci_state(state.get("statusCheckRollup") or []), state.get("reviewDecision") or "",
                state.get("mergeable") or "UNKNOWN")  # fmt: skip


def fetch() -> list[MyPR] | None:
    """Your open PRs (up to 50) and their state, through `gh`. None if `gh` can't say."""
    import subprocess

    try:
        found = _gh("search", "prs", "--author=@me", "--state=open", "--limit", "50",
                    "--json", "repository,number,title,url,isDraft")  # fmt: skip
        if not isinstance(found, list):
            return None
        out = [_with_state((f.get("repository") or {}).get("nameWithOwner", ""), f) for f in found]
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    return sorted(out, key=lambda p: ORDER.index(row(p).split(" ", 1)[0]))


def branch_pr(repo: str, branch: str) -> MyPR | None:
    """The open PR of a branch, with its state, or None (none, or `gh` can't say)."""
    import subprocess

    try:
        found = _gh("pr", "list", "-R", repo, "--head", branch, "--state", "open", "--limit", "1",
                    "--json", "number,title,url,isDraft")  # fmt: skip
        return _with_state(repo, found[0]) if isinstance(found, list) and found else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
