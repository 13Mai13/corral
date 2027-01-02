"""Past usage, from the transcripts under ~/.claude/projects: each assistant message once (at the
largest usage it was written with, like today's total in cost.py), with its day (UTC), project,
session and model. Views slice it by day, week or month. Costs are estimates at API list prices."""

import json
import os
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from .cost import message_cost


@dataclass
class Use:
    day: date
    project: str  # the folder's name
    session_id: str
    model: str
    input: int
    output: int
    cache_read: int
    cache_write: int
    cost: float  # estimated, at API list prices

    @property
    def tokens(self) -> int:
        return self.input + self.output + self.cache_read + self.cache_write


def read_usage(projects_dir: Path, since: date) -> list[Use]:
    """Every assistant message since `since`, once, oldest first."""
    cutoff = since.isoformat()
    found: dict[str, Use] = {}
    for path in Path(projects_dir).rglob("*.jsonl"):
        try:
            if date.fromtimestamp(path.stat().st_mtime) < since:
                continue  # not written to since: nothing new in it
            lines = path.read_bytes().splitlines()
        except OSError:
            continue
        for raw in lines:
            if b'"usage"' not in raw or b'"assistant"' not in raw:
                continue
            try:
                row = json.loads(raw)
            except ValueError:
                continue
            when = row.get("timestamp") or ""
            msg = row.get("message") or {}
            usage = msg.get("usage")
            if row.get("type") != "assistant" or when[:10] < cutoff or not isinstance(usage, dict):
                continue
            cc = usage.get("cache_creation_input_tokens") or 0
            use = Use(
                day=date.fromisoformat(when[:10]),
                project=os.path.basename((row.get("cwd") or "").rstrip("/")) or path.parent.name,
                session_id=row.get("sessionId") or "",
                model=msg.get("model") or "",
                input=int(usage.get("input_tokens") or 0),
                output=int(usage.get("output_tokens") or 0),
                cache_read=int(usage.get("cache_read_input_tokens") or 0),
                cache_write=int(cc),
                cost=message_cost(msg.get("model") or "", usage),
            )
            key = f"{msg.get('id') or row.get('uuid')}:{row.get('requestId') or ''}"
            old = found.get(key)
            if old is None or (use.cost, use.tokens) > (old.cost, old.tokens):
                found[key] = use
    return sorted(found.values(), key=lambda u: u.day)


def _period_start(day: date, period: str) -> date:
    if period == "week":
        return day - timedelta(days=day.weekday())
    if period == "month":
        return day.replace(day=1)
    return day


def _previous(start: date, period: str) -> date:
    if period == "week":
        return start - timedelta(days=7)
    if period == "month":
        return (start - timedelta(days=1)).replace(day=1)
    return start - timedelta(days=1)


def _label(start: date, period: str) -> str:
    if period == "week":
        return f"week of {start.day} {start:%b}"
    if period == "month":
        return f"{start:%B %Y}"
    return f"{start:%a} {start.day} {start:%b}"


def by_period(uses: list[Use], period: str, today: date, count: int) -> list[tuple[str, float, int]]:
    """(label, estimated cost, tokens) for the last `count` days, weeks or months, newest first,
    empty ones included (a quiet day is information too)."""
    totals: dict[date, tuple[float, int]] = {}
    for u in uses:
        start = _period_start(u.day, period)
        cost, tokens = totals.get(start, (0.0, 0))
        totals[start] = (cost + u.cost, tokens + u.tokens)
    out, start = [], _period_start(today, period)
    for _ in range(count):
        cost, tokens = totals.get(start, (0.0, 0))
        out.append((_label(start, period), round(cost, 6), tokens))
        start = _previous(start, period)
    return out


def by_key(uses: list[Use], key) -> list[tuple[str, float, int]]:
    """(name, estimated cost, tokens) per project, model… (`key` picks it), biggest cost first."""
    totals: dict[str, tuple[float, int]] = {}
    for u in uses:
        cost, tokens = totals.get(key(u), (0.0, 0))
        totals[key(u)] = (cost + u.cost, tokens + u.tokens)
    return sorted(((k, round(c, 6), t) for k, (c, t) in totals.items()), key=lambda r: (-r[1], -r[2]))


def _tokens(n: int) -> str:
    for size, unit in ((1_000_000, "M"), (1_000, "K")):
        if n >= size:
            return f"{n / size:.1f}{unit} tokens"
    return f"{n} tokens"


def table(title: str, rows: list[tuple[str, float, int]], show: str, width: int = 14) -> str:
    """A period per line: the estimate (unless you chose tokens or none) and the tokens."""
    lines = [title]
    for label, cost, tokens in rows:
        money = "" if show != "dollars" else (f"~${cost:,.2f}" if tokens else "·")
        used = _tokens(tokens) if tokens else "·"
        lines.append(
            f"  {label:<14}{money:>10}{used:>16}" if show == "dollars" else f"  {label:<14}{used:>16}"
        )
    return "\n".join(lines)
