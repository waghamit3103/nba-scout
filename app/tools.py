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


MAX_CANDIDATES = 10

STATS_SQL = """
SELECT COUNT(*) AS games,
       ROUND(AVG(s.minutes), 1) AS minutes,
       ROUND(AVG(s.points), 1) AS points,
       ROUND(AVG(s.rebounds), 1) AS rebounds,
       ROUND(AVG(s.assists), 1) AS assists,
       ROUND(AVG(s.threes_made), 1) AS threes_made,
       ROUND(AVG(s.threes_attempted), 1) AS threes_attempted,
       ROUND(1.0 * SUM(s.threes_made) / NULLIF(SUM(s.threes_attempted), 0), 3) AS three_pct
FROM (
    SELECT s.* FROM player_game_stats s JOIN games g ON g.id = s.game_id
    WHERE s.player_id = ? ORDER BY g.date DESC LIMIT ?
) AS s
"""


def find_players(conn: sqlite3.Connection, name: str) -> list[tuple[int, str, str | None]]:
    """Players whose name matches exactly (case-insensitive), else every partial match."""
    base = (
        "SELECT p.id, p.full_name, t.abbreviation FROM players p "
        "LEFT JOIN teams t ON t.id = p.team_id WHERE "
    )
    exact = conn.execute(base + "p.full_name = ? COLLATE NOCASE", (name,)).fetchall()
    if exact:
        return exact
    return conn.execute(
        base + "p.full_name LIKE ? ORDER BY p.full_name LIMIT ?",
        (f"%{name}%", MAX_CANDIDATES + 1),
    ).fetchall()


def get_player_stats(name: str, last_n: int | None = None, path: Path | None = None) -> dict[str, Any]:
    """Per-game averages for one player this season, or over their last_n games."""
    name = name.strip()
    if not name:
        return {"error": "Give a player name."}
    if last_n is not None and last_n < 1:
        return {"error": "last_n must be 1 or more."}

    try:
        conn = open_read_only(path)
    except FileNotFoundError as exc:
        return {"error": str(exc)}

    try:
        matches = find_players(conn, name)
        if not matches:
            return {"error": f"No player matches '{name}'."}
        if len(matches) > 1:
            names = [m[1] for m in matches[:MAX_CANDIDATES]]
            return {"error": f"'{name}' matches several players; use the full name.", "candidates": names}

        player_id, full_name, team = matches[0]
        # LIMIT -1 means no limit in SQLite.
        cursor = conn.execute(STATS_SQL, (player_id, last_n if last_n else -1))
        columns = [c[0] for c in cursor.description]
        row = cursor.fetchone()
    finally:
        conn.close()

    averages = dict(zip(columns, row))
    games = averages.pop("games")
    return {
        "player": full_name,
        "team": team,
        "games": games,
        "span": f"last {last_n} games" if last_n else "season",
        "per_game": averages if games else {},
    }


GET_PLAYER_STATS_TOOL: dict[str, Any] = {
    "name": "get_player_stats",
    "description": (
        "Get one player's per-game averages this season (minutes, points, rebounds, assists, threes made "
        "and attempted, three-point percentage), optionally over only their most recent games. "
        "Use the player's full name; a partial name works if only one player matches, otherwise the "
        "matching names come back as candidates."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Player name, e.g. 'Cade Cunningham'."},
            "last_n": {
                "type": "integer",
                "minimum": 1,
                "description": "Only average the player's most recent N games. Omit for the full season.",
            },
        },
        "required": ["name"],
    },
}


MAX_COMPARE = 5


def stat_leaders(players: list[dict[str, Any]]) -> dict[str, str]:
    """For each per-game stat, the player (or tied players) with the highest value."""
    leaders: dict[str, str] = {}
    stats = {stat for p in players for stat in p["per_game"]}
    for stat in sorted(stats):
        values = {p["player"]: p["per_game"].get(stat) for p in players}
        values = {name: v for name, v in values.items() if v is not None}
        if not values:
            continue
        best = max(values.values())
        leaders[stat] = " / ".join(name for name, v in values.items() if v == best)
    return leaders


def compare_players(names: list[str], last_n: int | None = None, path: Path | None = None) -> dict[str, Any]:
    """Side-by-side per-game averages for 2-5 players, plus who leads each stat."""
    cleaned = [n.strip() for n in names if n.strip()]
    if not 2 <= len(cleaned) <= MAX_COMPARE:
        return {"error": f"Give between 2 and {MAX_COMPARE} player names."}

    results = [get_player_stats(name, last_n=last_n, path=path) for name in cleaned]
    errors = {name: r for name, r in zip(cleaned, results) if "error" in r}
    if errors:
        return {"error": "Some players could not be found; fix these names and retry.", "problems": errors}

    if len({r["player"] for r in results}) < len(results):
        return {"error": "The same player was named twice."}

    return {
        "span": results[0]["span"],
        "players": results,
        "leaders": stat_leaders(results),
    }


COMPARE_PLAYERS_TOOL: dict[str, Any] = {
    "name": "compare_players",
    "description": (
        f"Compare 2 to {MAX_COMPARE} players side by side: each one's per-game averages (minutes, points, "
        "rebounds, assists, threes made and attempted, three-point percentage) for the season or their "
        "last N games, plus which player leads each stat. Unknown or ambiguous names come back as "
        "problems with candidate full names."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "names": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": 2,
                "maxItems": MAX_COMPARE,
                "description": "Player names, e.g. ['Cade Cunningham', 'Jalen Brunson'].",
            },
            "last_n": {
                "type": "integer",
                "minimum": 1,
                "description": "Only average each player's most recent N games. Omit for the full season.",
            },
        },
        "required": ["names"],
    },
}
