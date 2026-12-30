"""Review comments drafted by the agent, edited and approved by you, posted by corral.

A review session writes the comments it would post to a drafts file (plain text, one
`## path:line` or `## general` heading per comment). Nothing reaches GitHub until you look at
them in corral and say yes. Reading and building the review is pure; `post` calls `gh`."""

import re
from dataclasses import dataclass

HEADING = re.compile(r"^## (?:(general)|(\S+):(\d+))\s*$")


@dataclass
class Draft:
    path: str
    line: int  # in the PR's new version of the file
    body: str


def template(repo: str, number: str) -> str:
    return (
        f"# Review drafts for {repo}#{number}. corral posts them only after you approve.\n"
        "# One comment per heading: `## path:line` (a line in the PR's new version of a file)\n"
        "# or `## general` (the review's own text), then the comment. Lines starting with\n"
        "# `# ` are notes like these, not comments.\n"
    )


def parse(text: str) -> tuple[str, list[Draft]]:
    """(the review's general text, the line comments). Empty or unclear sections are skipped."""
    general: list[str] = []
    comments: list[Draft] = []
    target: tuple[str, int] | None | str = None  # (path, line), "general", or None: not a comment
    body: list[str] = []

    def close() -> None:
        text = "\n".join(body).strip()
        if text and target == "general":
            general.append(text)
        elif text and isinstance(target, tuple):
            comments.append(Draft(target[0], target[1], text))

    for line in text.splitlines():
        if line.startswith("# ") or line == "#":
            continue
        if line.startswith("## "):
            close()
            body = []
            m = HEADING.match(line)
            target = "general" if m and m[1] else (m[2], int(m[3])) if m else None
            continue
        body.append(line)
    close()
    return "\n\n".join(general), comments


def review_payload(general: str, comments: list[Draft]) -> dict:
    """What `POST /repos/{repo}/pulls/{n}/reviews` takes: one review holding every comment.
    A plain comment review: approving or requesting changes stays your call, on GitHub."""
    return {
        "event": "COMMENT",
        "body": general,
        "comments": [{"path": c.path, "line": c.line, "side": "RIGHT", "body": c.body} for c in comments],
    }


def path(repo: str, number: str):
    """Where a PR's drafts live (corral's state folder, never the repo)."""
    from . import paths

    return paths.STATE_DIR / "drafts" / f"{repo.replace('/', '__')}#{number}.md"


def post(repo: str, number: str, general: str, comments: list[Draft]) -> str | None:
    """Post the review with `gh`. None when it went through, else what GitHub said."""
    import json
    import subprocess

    try:
        res = subprocess.run(
            ["gh", "api", "-X", "POST", f"repos/{repo}/pulls/{number}/reviews", "--input", "-"],
            input=json.dumps(review_payload(general, comments)), capture_output=True, text=True, timeout=60,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as e:
        return str(e)
    return None if res.returncode == 0 else (res.stderr.strip() or res.stdout.strip() or "gh failed")
