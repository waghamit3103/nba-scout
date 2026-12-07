"""SQLite schema and connection helpers for the NBA scouting agent."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = REPO_ROOT / "data" / "nba.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY,          -- nba_api team id
    abbreviation TEXT,
    name TEXT,
    city TEXT
);

CREATE TABLE IF NOT EXISTS players (
    id INTEGER PRIMARY KEY,          -- nba_api player id
    full_name TEXT,
    team_id INTEGER REFERENCES teams(id),
    position TEXT
);

CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY,          -- nba_api game id, e.g. 0022600001 -> 22600001
    date TEXT,                       -- YYYY-MM-DD
    home_team_id INTEGER REFERENCES teams(id),
    away_team_id INTEGER REFERENCES teams(id),
    home_score INTEGER,
    away_score INTEGER
);

CREATE TABLE IF NOT EXISTS player_game_stats (
    player_id INTEGER REFERENCES players(id),
    game_id INTEGER REFERENCES games(id),
    minutes REAL,
    points INTEGER,
    rebounds INTEGER,
    assists INTEGER,
    threes_made INTEGER,
    threes_attempted INTEGER,
    PRIMARY KEY (player_id, game_id)
);

CREATE INDEX IF NOT EXISTS idx_pgs_game ON player_game_stats(game_id);
CREATE INDEX IF NOT EXISTS idx_players_team ON players(team_id);
"""


def db_path() -> Path:
    """Database location; override with the NBA_DB_PATH environment variable."""
    return Path(os.environ.get("NBA_DB_PATH", DEFAULT_DB_PATH))


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    """Open a connection with foreign keys enabled."""
    target = Path(path) if path is not None else db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    """Create all tables if they do not exist yet."""
    conn.executescript(SCHEMA)
    conn.commit()
