"""Today's Claude Code spend, from the transcripts, at API list prices.

The day starts at UTC midnight. Every assistant message in every transcript under
~/.claude/projects (subagents and `claude -p` runs included) counts once, keyed
by message id + request id; when the same message is written more than once the
largest usage wins.
"""

import json
import os
import re
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

# $ per million tokens: (input, output, cache read). Cache writes are 1.25x input
# (5 minutes) and 2x input (1 hour). Longest prefix wins.
PRICES: dict[str, tuple[float, float, float]] = {
    "claude-fable-5-2": (8.0, 40.0, 0.20),
    "claude-mythos-5-2": (8.0, 40.0, 0.20),
    "claude-fable-5-1": (10.0, 50.0, 0.25),
    "claude-mythos-5-1": (10.0, 50.0, 0.25),
    "claude-fable-5": (10.0, 50.0, 1.00),
    "claude-mythos-5": (10.0, 50.0, 1.00),
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-opus-5": (5.0, 25.0, 0.50),
    "claude-opus-4-8": (5.0, 25.0, 0.50),
    "claude-opus-4-7": (5.0, 25.0, 0.50),
    "claude-opus-4-6": (5.0, 25.0, 0.50),
    "claude-opus-4-5": (5.0, 25.0, 0.50),
    "claude-opus-4": (15.0, 75.0, 1.50),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-sonnet-5": (2.0, 10.0, 0.20),
    "claude-sonnet-4": (3.0, 15.0, 0.30),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-haiku-4-5": (1.0, 5.0, 0.10),
    "claude-3-5-haiku": (0.80, 4.0, 0.08),
}
HAIKU_55_LONG = (0.50, 2.50, 0.05)  # prompts over 100K tokens
FALLBACK = PRICES["claude-opus-5-5"]
WEB_SEARCH_PER_REQUEST = 10.0 / 1000


def price_for(model: str) -> tuple[float, float, float] | None:
    m = re.sub(r"\[.*?\]$", "", model.strip().lower())
    m = m.removeprefix("anthropic.").removeprefix("us.anthropic.").removeprefix("global.anthropic.")
    best = None
    for prefix in PRICES:
        if m.startswith(prefix) and (best is None or len(prefix) > len(best)):
            best = prefix
    return PRICES[best] if best else None


def message_cost(model: str, usage: dict) -> float:
    if not model or model.startswith("<"):  # "<synthetic>" rows
        return 0.0
    inp = usage.get("input_tokens") or 0
    out = usage.get("output_tokens") or 0
    read = usage.get("cache_read_input_tokens") or 0
    cc = usage.get("cache_creation") or {}
    w1h = cc.get("ephemeral_1h_input_tokens") or 0
    w5m = cc.get("ephemeral_5m_input_tokens")
    if w5m is None:
        w5m = max((usage.get("cache_creation_input_tokens") or 0) - w1h, 0)
    p_in, p_out, p_read = price_for(model) or FALLBACK
    if price_for(model) == PRICES["claude-haiku-5-5"] and inp + read + w5m + w1h > 100_000:
        p_in, p_out, p_read = HAIKU_55_LONG
    cost = (inp * p_in + out * p_out + read * p_read + w5m * p_in * 1.25 + w1h * p_in * 2.0) / 1e6
    if usage.get("speed") == "fast":
        cost *= 2
    searches = (usage.get("server_tool_use") or {}).get("web_search_requests") or 0
    return cost + searches * WEB_SEARCH_PER_REQUEST


SHOWS = ("dollars", "tokens", "none")


def header_amount(show: str, total: float, cap: float, tokens: int, ready: bool) -> str:
    """The header's amount: an estimate in dollars (`~`: API list prices on your transcripts, not
    your bill), the tokens, or nothing."""
    if show == "none":
        return ""
    if not ready:
        return "counting…"
    if show == "tokens":
        for size, unit in ((1_000_000, "M"), (1_000, "K")):
            if tokens >= size:
                return f"{tokens / size:.1f}{unit} tokens"
        return f"{tokens} tokens"
    return f"~${total:,.2f} / ${cap:,.0f}"


def utc_day_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(UTC)
    return now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


@dataclass
class _FileState:
    inode: int
    offset: int
    partial: bytes = b""


class CostTracker:
    def __init__(self, projects_dir: Path):
        self.projects_dir = projects_dir
        self._lock = threading.Lock()
        self._reset(utc_day_start())

    def _reset(self, day: datetime) -> None:
        self.day = day
        self._files: dict[Path, _FileState] = {}
        self._by_key: dict[str, tuple[str, float, int]] = {}  # key -> (session id, cost, tokens)
        self.total = 0.0
        self.tokens = 0  # every token in, out and through the cache, counted like the cost
        self.per_session: dict[str, float] = {}
        self.ready = False

    def snapshot(self) -> tuple[float, dict[str, float], bool]:
        with self._lock:
            return self.total, dict(self.per_session), self.ready

    def refresh(self, now: datetime | None = None) -> None:
        day = utc_day_start(now)
        with self._lock:
            if day != self.day:
                self._reset(day)
        day_ts = day.timestamp()
        day_iso = day.strftime("%Y-%m-%dT%H:%M:%S")
        for path in self.projects_dir.rglob("*.jsonl"):
            try:
                st = path.stat()
            except OSError:
                continue
            if st.st_mtime < day_ts:
                continue
            self._read_new(path, st, day_iso)
        with self._lock:
            self.ready = True

    def _read_new(self, path: Path, st: os.stat_result, day_iso: str) -> None:
        fs = self._files.get(path)
        if fs is None or fs.inode != st.st_ino or st.st_size < fs.offset:
            fs = _FileState(inode=st.st_ino, offset=0)
            self._files[path] = fs
        if st.st_size == fs.offset:
            return
        with open(path, "rb") as f:
            f.seek(fs.offset)
            chunk = f.read(st.st_size - fs.offset)
        fs.offset += len(chunk)
        data = fs.partial + chunk
        lines = data.split(b"\n")
        fs.partial = lines.pop()
        for raw in lines:
            if b'"usage"' not in raw or b'"assistant"' not in raw:
                continue
            try:
                row = json.loads(raw)
            except ValueError:
                continue
            self._add(row, day_iso)

    def _add(self, row: dict, day_iso: str) -> None:
        if row.get("type") != "assistant":
            return
        if (row.get("timestamp") or "") < day_iso:
            return
        msg = row.get("message") or {}
        usage = msg.get("usage")
        if not isinstance(usage, dict):
            return
        key = f"{msg.get('id') or row.get('uuid')}:{row.get('requestId') or ''}"
        cost = message_cost(msg.get("model") or "", usage)
        tokens = sum(int(usage.get(k) or 0) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                                      "cache_creation_input_tokens"))  # fmt: skip
        sid = row.get("sessionId") or ""
        with self._lock:  # a message counts once, at the most it was ever written with
            _, old_cost, old_tokens = self._by_key.get(key, (sid, 0.0, 0))
            if cost <= old_cost and tokens <= old_tokens:
                return
            new_cost, new_tokens = max(cost, old_cost), max(tokens, old_tokens)
            self._by_key[key] = (sid, new_cost, new_tokens)
            self.total += new_cost - old_cost
            self.tokens += new_tokens - old_tokens
            self.per_session[sid] = self.per_session.get(sid, 0.0) + new_cost - old_cost
