#!/usr/bin/env python3
"""Recover a tool-call trace for a finished Hermes run, so Hermes rows can earn trace credit.

`hermes -z ... --usage-file U` writes the run's `session_id` into U; Hermes stores every tool
call in its SQLite session store. This reads that store READ-ONLY and returns steps in the
harness trace format ({"tool", "args", "exit"}), with Hermes tool names mapped onto the names
trace rules use:

  terminal -> bash   execute_code -> python   search_files -> grep   (others unchanged)

Subagent (delegate_task) calls live in child sessions and are not included.

  python hermes_trace.py <session_id> [--db PATH]      # print the trace as JSONL
"""
from __future__ import annotations
import json, os, sqlite3, sys
from pathlib import Path

TOOL_MAP = {"terminal": "bash", "execute_code": "python", "search_files": "grep"}


def default_db() -> Path:
    return Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes") / "state.db"


def _exit(content: str | None):
    try:
        j = json.loads(content or "")
    except (json.JSONDecodeError, TypeError):
        return None
    return j.get("exit_code") if isinstance(j, dict) else None


def hermes_trace(session_id: str, db: Path | None = None) -> list[dict] | None:
    """Steps in call order, or None if the store or session can't be read (no receipts)."""
    db = db or default_db()
    if not session_id or not db.exists():
        return None
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        rows = con.execute("SELECT role, tool_calls, tool_call_id, content FROM messages "
                           "WHERE session_id = ? ORDER BY id", (session_id,)).fetchall()
        con.close()
    except sqlite3.Error:
        return None
    if not rows:
        return None
    exits = {r[2]: _exit(r[3]) for r in rows if r[0] == "tool" and r[2]}
    steps = []
    for role, calls, _, _ in rows:
        if role != "assistant" or not calls:
            continue
        try:
            calls = json.loads(calls)
        except json.JSONDecodeError:
            continue
        for c in calls:
            fn = c.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {"raw": fn.get("arguments")}
            name = fn.get("name") or "?"
            steps.append({"tool": TOOL_MAP.get(name, name), "args": args, "exit": exits.get(c.get("id")),
                          "hermes_tool": name})
    return steps


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument("session_id"); ap.add_argument("--db")
    a = ap.parse_args()
    t = hermes_trace(a.session_id, Path(a.db) if a.db else None)
    if t is None:
        sys.exit(f"no trace for {a.session_id}")
    for s in t:
        print(json.dumps(s))
