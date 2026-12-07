"""Tools the agent can call. Each tool is a JSON schema plus a plain handler function."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

from app.db import db_path

MAX_ROWS = 200

# Words that only show up in statements that change data or the database itself.
FORBIDDEN = re.compile(
    r"\b(insert|update|delete|replace|drop|alter|create|attach|detach|pragma|vacuum|reindex|analyze)\b",
    re.IGNORECASE,
)


def strip_sql_comments(query: str) -> str:
    query = re.sub(r"/\*.*?\*/", " ", query, flags=re.DOTALL)
    return re.sub(r"--[^\n]*", " ", query)


def check_select(query: str) -> str:
    """Return the cleaned query if it is a single read-only SELECT, else raise ValueError."""
    cleaned = strip_sql_comments(query).strip().rstrip(";").strip()
    if not cleaned:
        raise ValueError("Empty query.")
    if ";" in cleaned:
        raise ValueError("Only one statement is allowed.")
    if not re.match(r"^(select|with)\b", cleaned, re.IGNORECASE):
        raise ValueError("Only SELECT queries are allowed.")
    if FORBIDDEN.search(cleaned):
        raise ValueError("Only read-only SELECT queries are allowed.")
    return cleaned


def open_read_only(path: Path | None = None) -> sqlite3.Connection:
    """Open the database in read-only mode, so even a missed check can't write."""
    target = Path(path) if path is not None else db_path()
    if not target.exists():
        raise FileNotFoundError(f"{target} not found. Run `python -m ingest.load_data` first.")
    conn = sqlite3.connect(f"file:{target}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only = ON")
    return conn


def run_sql(query: str, max_rows: int = MAX_ROWS, path: Path | None = None) -> dict[str, Any]:
    """Run a read-only SELECT and return columns and rows, or an error message for the agent."""
    try:
        cleaned = check_select(query)
    except ValueError as exc:
        return {"error": str(exc)}

    try:
        conn = open_read_only(path)
    except FileNotFoundError as exc:
        return {"error": str(exc)}

    try:
        cursor = conn.execute(cleaned)
        columns = [c[0] for c in cursor.description or []]
        rows = cursor.fetchmany(max_rows + 1)
    except sqlite3.Error as exc:
        return {"error": f"SQL error: {exc}"}
    finally:
        conn.close()

    truncated = len(rows) > max_rows
    rows = rows[:max_rows]
    return {
        "columns": columns,
        "rows": [list(r) for r in rows],
        "row_count": len(rows),
        "truncated": truncated,
    }


RUN_SQL_TOOL: dict[str, Any] = {
    "name": "run_sql",
    "description": (
        "Run one read-only SQLite SELECT against the current-season NBA database and get the rows back. "
        "Tables: teams(id, abbreviation, name, city); players(id, full_name, team_id, position); "
        "games(id, date, home_team_id, away_team_id, home_score, away_score); "
        "player_game_stats(player_id, game_id, minutes, points, rebounds, assists, threes_made, "
        f"threes_attempted). Results are capped at {MAX_ROWS} rows, so aggregate or use LIMIT."
    ),
    "input_schema": {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "A single SELECT statement."}},
        "required": ["query"],
    },
}
