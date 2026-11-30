#!/usr/bin/env python3
"""Live, dependency-free TUI for local OpenCode token statistics.

Reads OpenCode's SQLite database in read-only mode.  It never modifies the DB.

Keys:
  1 today   2 yesterday   3 last 7 days   4 last 30 days
  5 current month   6 previous month   7 current year   8 all time
  g cycle grouping (model/provider/project/day)   r refresh   q quit
  arrows/PgUp/PgDn scroll   +/- change auto-refresh interval

Usage:
  python3 opencode_stats_tui.py
  python3 opencode_stats_tui.py --db /path/to/opencode.db --refresh 5
"""

from __future__ import annotations

import argparse
import calendar
import curses
import datetime as dt
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


TOKEN_KEYS = {
    "input": ("input", "inputTokens", "input_tokens", "tokens_input"),
    "output": ("output", "outputTokens", "output_tokens", "tokens_output"),
    "reasoning": ("reasoning", "reasoningTokens", "reasoning_tokens", "tokens_reasoning"),
    "cache_read": ("cache_read", "cacheRead", "cacheReadTokens", "cache_read_tokens", "tokens_cache_read"),
    "cache_write": ("cache_write", "cacheWrite", "cacheWriteTokens", "cache_write_tokens", "tokens_cache_write"),
}


@dataclass
class Event:
    timestamp: float
    provider: str = "unknown"
    model: str = "unknown"
    project: str = "unknown"
    session: str = "unknown"
    input: int = 0
    output: int = 0
    reasoning: int = 0
    cache_read: int = 0
    cache_write: int = 0
    cost: float = 0.0

    @property
    def fresh(self) -> int:
        return self.input + self.output + self.reasoning

    @property
    def total(self) -> int:
        return self.fresh + self.cache_read + self.cache_write


def number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def first(mapping: dict[str, Any], names: Iterable[str], default: Any = None) -> Any:
    for name in names:
        if name in mapping and mapping[name] not in (None, ""):
            return mapping[name]
    return default


def token_value(usage: dict[str, Any], kind: str) -> int:
    value = first(usage, TOKEN_KEYS[kind], 0)
    if isinstance(value, dict):
        value = first(value, ("read", "write", "total"), 0)
    return max(0, int(number(value)))


def timestamp_value(obj: dict[str, Any], row: sqlite3.Row) -> float:
    candidates: list[Any] = []
    timing = obj.get("time")
    if isinstance(timing, dict):
        candidates += [timing.get("completed"), timing.get("created"), timing.get("updated")]
    candidates += [obj.get("time_created"), obj.get("createdAt"), obj.get("created_at")]
    for key in ("time_created", "created_at", "timestamp", "time_updated", "updated_at"):
        if key in row.keys():
            candidates.append(row[key])
    for value in candidates:
        if value is None:
            continue
        if isinstance(value, str):
            try:
                return dt.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
            except ValueError:
                continue
        numeric = number(value)
        if numeric > 10_000_000_000:  # milliseconds
            numeric /= 1000
        if numeric > 0:
            return numeric
    return time.time()


def usage_dict(obj: dict[str, Any]) -> dict[str, Any] | None:
    for key in ("tokens", "usage", "tokenUsage", "token_usage"):
        value = obj.get(key)
        if isinstance(value, dict):
            return value
    if any(name in obj for names in TOKEN_KEYS.values() for name in names):
        return obj
    return None


def event_from_object(obj: dict[str, Any], row: sqlite3.Row, project: str) -> Event | None:
    usage = usage_dict(obj)
    if usage is None:
        return None
    values = {kind: token_value(usage, kind) for kind in TOKEN_KEYS}
    if not any(values.values()):
        return None
    role = str(obj.get("role", "assistant")).lower()
    if role not in ("assistant", "model", ""):
        return None
    provider = str(first(obj, ("providerID", "providerId", "provider", "provider_id"), "unknown"))
    model = str(first(obj, ("modelID", "modelId", "model", "model_id"), "unknown"))
    session = str(first(obj, ("sessionID", "sessionId", "session_id"), first(dict(row), ("session_id", "sessionID"), "unknown")))
    return Event(
        timestamp=timestamp_value(obj, row), provider=provider, model=model,
        project=project, session=session, cost=number(first(obj, ("cost", "totalCost", "total_cost"), 0)),
        **values,
    )


def walk_objects(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        # Usage is normally attached to the parent; descending into it would
        # count the same token record twice.
        for key, child in value.items():
            if key not in ("tokens", "usage", "tokenUsage", "token_usage"):
                yield from walk_objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_objects(child)


class OpenCodeDB:
    def __init__(self, path: Path):
        self.path = path
        self.warning = ""

    def connect(self) -> sqlite3.Connection:
        uri = f"file:{self.path.resolve()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=2)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def tables(conn: sqlite3.Connection) -> set[str]:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}

    @staticmethod
    def project_map(conn: sqlite3.Connection, tables: set[str]) -> dict[str, str]:
        result: dict[str, str] = {}
        if "session" not in tables:
            return result
        cols = {r[1] for r in conn.execute("PRAGMA table_info(session)")}
        id_col = "id" if "id" in cols else None
        project_col = next((x for x in ("directory", "project_id", "projectID", "path") if x in cols), None)
        if id_col and project_col:
            for row in conn.execute(f'SELECT "{id_col}", "{project_col}" FROM session'):
                result[str(row[0])] = str(row[1] or "unknown")
        return result

    def load(self) -> list[Event]:
        with self.connect() as conn:
            tables = self.tables(conn)
            projects = self.project_map(conn, tables)
            events: list[Event] = []
            sources = [name for name in ("session_message", "message") if name in tables]
            for table in sources:
                rows = conn.execute(f'SELECT * FROM "{table}"').fetchall()
                for row in rows:
                    session_id = str(first(dict(row), ("session_id", "sessionID"), "unknown"))
                    project = projects.get(session_id, "unknown")
                    seen: set[tuple[int, int, int, int, int]] = set()
                    for value in row:
                        if not isinstance(value, str) or not value.lstrip().startswith(("{", "[")):
                            continue
                        try:
                            decoded = json.loads(value)
                        except (json.JSONDecodeError, TypeError):
                            continue
                        for obj in walk_objects(decoded):
                            event = event_from_object(obj, row, project)
                            if event:
                                signature = (event.input, event.output, event.reasoning, event.cache_read, event.cache_write)
                                if signature not in seen:
                                    seen.add(signature)
                                    events.append(event)
            if events:
                self.warning = ""
                return events
            return self._session_fallback(conn, tables, projects)

    def _session_fallback(self, conn: sqlite3.Connection, tables: set[str], projects: dict[str, str]) -> list[Event]:
        if "session" not in tables:
            raise RuntimeError("No message/session_message/session usage tables found")
        cols = {r[1] for r in conn.execute("PRAGMA table_info(session)")}
        required = set(name for names in TOKEN_KEYS.values() for name in names) & cols
        if not required:
            raise RuntimeError("OpenCode database contains no recognizable token fields")
        self.warning = "Session-level fallback: usage is assigned to each session's last-updated date"
        result: list[Event] = []
        for row in conn.execute("SELECT * FROM session"):
            data = dict(row)
            usage = data
            sid = str(data.get("id", "unknown"))
            values = {kind: token_value(usage, kind) for kind in TOKEN_KEYS}
            if any(values.values()):
                result.append(Event(
                    timestamp=timestamp_value({}, row), provider=str(data.get("provider_id", "unknown")),
                    model=str(data.get("model_id", "unknown")), project=projects.get(sid, "unknown"),
                    session=sid, cost=number(data.get("cost", 0)), **values,
                ))
        return result


def discover_db(explicit: str | None) -> Path:
    if explicit:
        path = Path(explicit).expanduser()
        if path.is_file():
            return path
        raise FileNotFoundError(path)
    if shutil.which("opencode"):
        try:
            output = subprocess.check_output(["opencode", "db", "path"], text=True, timeout=4).strip()
            path = Path(output).expanduser()
            if path.is_file():
                return path
        except (subprocess.SubprocessError, OSError):
            pass
    candidates = [Path.home() / ".local/share/opencode/opencode.db"]
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        candidates.insert(0, Path(xdg) / "opencode/opencode.db")
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError("OpenCode database not found; pass --db PATH")


def bounds(preset: str, now: dt.datetime) -> tuple[float | None, float | None, str]:
    local = now.astimezone()
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    if preset == "today": return midnight.timestamp(), None, "Today"
    if preset == "yesterday": return (midnight-dt.timedelta(days=1)).timestamp(), midnight.timestamp(), "Yesterday"
    if preset == "7d": return (local-dt.timedelta(days=7)).timestamp(), None, "Rolling 7 days"
    if preset == "30d": return (local-dt.timedelta(days=30)).timestamp(), None, "Rolling 30 days"
    if preset == "month": return midnight.replace(day=1).timestamp(), None, "Current month"
    if preset == "previous-month":
        end = midnight.replace(day=1)
        prev_day = end-dt.timedelta(days=1)
        start = prev_day.replace(day=1)
        return start.timestamp(), end.timestamp(), start.strftime("%B %Y")
    if preset == "year": return midnight.replace(month=1, day=1).timestamp(), None, "Current year"
    return None, None, "All time"


def human(n: int | float) -> str:
    n = float(n)
    for suffix in ("", "K", "M", "B", "T"):
        if abs(n) < 1000:
            return f"{n:.1f}{suffix}" if suffix and n < 100 else f"{n:.0f}{suffix}"
        n /= 1000
    return f"{n:.1f}P"


def aggregate(events: list[Event], group: str) -> list[tuple[str, Event, int]]:
    buckets: dict[str, Event] = {}
    counts: dict[str, int] = {}
    for e in events:
        if group == "model": key = f"{e.provider}/{e.model}"
        elif group == "provider": key = e.provider
        elif group == "project": key = e.project
        else: key = dt.datetime.fromtimestamp(e.timestamp).astimezone().strftime("%Y-%m-%d")
        if key not in buckets:
            buckets[key] = Event(0)
            counts[key] = 0
        b = buckets[key]
        for field in ("input", "output", "reasoning", "cache_read", "cache_write"):
            setattr(b, field, getattr(b, field) + getattr(e, field))
        b.cost += e.cost
        counts[key] += 1
    return sorted(((k, v, counts[k]) for k, v in buckets.items()), key=lambda x: x[1].total, reverse=True)


class App:
    presets = {"1":"today", "2":"yesterday", "3":"7d", "4":"30d", "5":"month", "6":"previous-month", "7":"year", "8":"all"}
    groups = ["model", "provider", "project", "day"]

    def __init__(self, db: OpenCodeDB, refresh: int):
        self.db, self.refresh = db, max(1, refresh)
        self.preset, self.group, self.scroll = "month", "model", 0
        self.events: list[Event] = []
        self.error = ""
        self.last_load = 0.0

    def load(self) -> None:
        try:
            self.events = self.db.load()
            self.error = ""
        except Exception as exc:  # keep TUI alive while OpenCode migrates/locks DB
            self.error = f"{type(exc).__name__}: {exc}"
        self.last_load = time.time()

    @staticmethod
    def put(win: Any, y: int, x: int, text: str, attr: int = 0) -> None:
        h, w = win.getmaxyx()
        if 0 <= y < h and x < w:
            try: win.addnstr(y, x, text, max(0, w-x-1), attr)
            except curses.error: pass

    def draw(self, stdscr: Any) -> None:
        stdscr.erase()
        h, w = stdscr.getmaxyx()
        start, end, label = bounds(self.preset, dt.datetime.now().astimezone())
        visible = [e for e in self.events if (start is None or e.timestamp >= start) and (end is None or e.timestamp < end)]
        total = Event(0)
        for e in visible:
            for field in ("input", "output", "reasoning", "cache_read", "cache_write"):
                setattr(total, field, getattr(total, field)+getattr(e, field))
            total.cost += e.cost
        cache_pct = 100*total.cache_read/total.total if total.total else 0
        title = f" OpenCode Live Stats | {label} | group: {self.group} | refresh: {self.refresh}s "
        self.put(stdscr, 0, 0, title.ljust(w-1), curses.A_REVERSE)
        self.put(stdscr, 2, 1, f"Total {human(total.total):>8}   Fresh {human(total.fresh):>8}   Cache read {human(total.cache_read):>8} ({cache_pct:4.1f}%)")
        self.put(stdscr, 3, 1, f"Input {human(total.input):>8}   Output {human(total.output):>8}   Reasoning {human(total.reasoning):>8}   Cache write {human(total.cache_write):>8}")
        self.put(stdscr, 4, 1, f"Cost ${total.cost:,.4f}   Calls {len(visible):,}   DB {self.db.path}")
        status = self.error or self.db.warning
        if status: self.put(stdscr, 5, 1, status, curses.A_BOLD)
        header_y = 7
        self.put(stdscr, header_y, 1, f"{'Name':<38} {'Total':>10} {'Fresh':>10} {'Cache':>10} {'Out':>9} {'Cost':>9} {'Calls':>7}", curses.A_UNDERLINE)
        rows = aggregate(visible, self.group)
        page = max(1, h-header_y-3)
        self.scroll = min(self.scroll, max(0, len(rows)-page))
        for idx, (name, e, calls) in enumerate(rows[self.scroll:self.scroll+page], header_y+1):
            max_name = max(8, min(38, w-62))
            line = f"{name[:max_name]:<{max_name}} {human(e.total):>10} {human(e.fresh):>10} {human(e.cache_read):>10} {human(e.output):>9} ${e.cost:>8.3f} {calls:>7}"
            self.put(stdscr, idx, 1, line)
        footer = "1 today 2 yesterday 3 7d 4 30d 5 month 6 prev 7 year 8 all | g group r refresh +/- speed q quit"
        self.put(stdscr, h-1, 0, footer.ljust(w-1), curses.A_REVERSE)
        stdscr.refresh()

    def run(self, stdscr: Any) -> None:
        curses.curs_set(0)
        stdscr.timeout(250)
        self.load()
        while True:
            if time.time()-self.last_load >= self.refresh: self.load()
            self.draw(stdscr)
            key = stdscr.getch()
            if key in (ord("q"), 27): return
            char = chr(key) if 0 <= key < 256 else ""
            if char in self.presets: self.preset, self.scroll = self.presets[char], 0
            elif char == "g": self.group = self.groups[(self.groups.index(self.group)+1)%len(self.groups)]; self.scroll = 0
            elif char == "r": self.load()
            elif char in "+=": self.refresh = min(300, self.refresh+1)
            elif char in "-_": self.refresh = max(1, self.refresh-1)
            elif key == curses.KEY_UP: self.scroll = max(0, self.scroll-1)
            elif key == curses.KEY_DOWN: self.scroll += 1
            elif key == curses.KEY_PPAGE: self.scroll = max(0, self.scroll-10)
            elif key == curses.KEY_NPAGE: self.scroll += 10


def main() -> int:
    parser = argparse.ArgumentParser(description="Live TUI for OpenCode token statistics")
    parser.add_argument("--db", help="OpenCode SQLite path (auto-detected by default)")
    parser.add_argument("--refresh", type=int, default=10, help="auto-refresh seconds (default: 10)")
    parser.add_argument("--version", action="version", version="opencode-stats-tui 1.0.0")
    args = parser.parse_args()
    try:
        path = discover_db(args.db)
        curses.wrapper(App(OpenCodeDB(path), args.refresh).run)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
