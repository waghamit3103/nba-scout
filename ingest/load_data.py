"""Load current-season NBA data from nba_api into data/nba.db.

Usage (from the repo root):
    python -m ingest.load_data                # current season, e.g. 2026-27
    python -m ingest.load_data --season 2025-26

Re-running is safe: every table is keyed on nba_api ids and rows are upserted.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any, Callable

import pandas as pd

# Allow `python ingest/load_data.py` as well as `python -m ingest.load_data`.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import connect, db_path, init_schema  # noqa: E402

REQUEST_TIMEOUT = 60
MAX_ATTEMPTS = 4
PAUSE_BETWEEN_CALLS = 1.0  # stats.nba.com throttles bursts of requests


def current_season(today: dt.date | None = None) -> str:
    """Season string for a date: the NBA season starts in October."""
    today = today or dt.date.today()
    start = today.year if today.month >= 10 else today.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def with_retries(fetch: Callable[[], pd.DataFrame], label: str) -> pd.DataFrame:
    """Call an nba_api fetch with backoff, since stats.nba.com is flaky."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            frame = fetch()
            time.sleep(PAUSE_BETWEEN_CALLS)
            return frame
        except Exception as exc:  # nba_api raises plain requests errors
            if attempt == MAX_ATTEMPTS:
                raise RuntimeError(
                    f"Could not fetch {label} from stats.nba.com after {MAX_ATTEMPTS} tries: {exc}"
                ) from exc
            wait = 5 * attempt
            print(f"  {label}: attempt {attempt} failed ({exc.__class__.__name__}), retrying in {wait}s")
            time.sleep(wait)
    raise AssertionError("unreachable")


# ---------- fetch (network) ----------

def fetch_teams() -> pd.DataFrame:
    from nba_api.stats.static import teams

    return pd.DataFrame(teams.get_teams())


def fetch_player_index(season: str) -> pd.DataFrame:
    from nba_api.stats.endpoints import playerindex

    return with_retries(
        lambda: playerindex.PlayerIndex(season=season, timeout=REQUEST_TIMEOUT).get_data_frames()[0],
        "player index",
    )


def fetch_game_log(season: str, mode: str) -> pd.DataFrame:
    """mode 'T' = one row per team per game, 'P' = one row per player per game."""
    from nba_api.stats.endpoints import leaguegamelog

    return with_retries(
        lambda: leaguegamelog.LeagueGameLog(
            season=season,
            player_or_team_abbreviation=mode,
            season_type_all_star="Regular Season",
            timeout=REQUEST_TIMEOUT,
        ).get_data_frames()[0],
        f"{'team' if mode == 'T' else 'player'} game log",
    )


# ---------- transform (pure, unit tested) ----------

def team_rows(raw: pd.DataFrame) -> list[tuple[int, str, str, str]]:
    return [
        (int(r.id), str(r.abbreviation), str(r.full_name), str(r.city))
        for r in raw.itertuples(index=False)
    ]


def game_rows(team_log: pd.DataFrame) -> list[tuple[int, str, int, int, int, int]]:
    """Pair the two team rows of each game. 'DET vs. BOS' is home, 'DET @ BOS' is away."""
    games: dict[int, dict[str, Any]] = {}
    for r in team_log.itertuples(index=False):
        game = games.setdefault(int(r.GAME_ID), {"date": str(r.GAME_DATE)[:10]})
        side = "away" if "@" in str(r.MATCHUP) else "home"
        game[f"{side}_team_id"] = int(r.TEAM_ID)
        game[f"{side}_score"] = int(r.PTS) if pd.notna(r.PTS) else None
    return [
        (gid, g["date"], g["home_team_id"], g["away_team_id"], g["home_score"], g["away_score"])
        for gid, g in sorted(games.items())
        if "home_team_id" in g and "away_team_id" in g
    ]


def player_rows(
    index: pd.DataFrame, player_log: pd.DataFrame, valid_team_ids: set[int]
) -> list[tuple[int, str, int | None, str | None]]:
    """Players from the season index, plus anyone who logged a game but is missing from it."""
    players: dict[int, tuple[int, str, int | None, str | None]] = {}
    for r in index.itertuples(index=False):
        team_id = int(r.TEAM_ID) if pd.notna(r.TEAM_ID) and int(r.TEAM_ID) in valid_team_ids else None
        position = str(r.POSITION) if pd.notna(r.POSITION) and str(r.POSITION) else None
        name = f"{r.PLAYER_FIRST_NAME} {r.PLAYER_LAST_NAME}".strip()
        players[int(r.PERSON_ID)] = (int(r.PERSON_ID), name, team_id, position)

    if not player_log.empty:
        latest = player_log.sort_values("GAME_DATE").groupby("PLAYER_ID").tail(1)
        for r in latest.itertuples(index=False):
            pid = int(r.PLAYER_ID)
            if pid not in players:
                team_id = int(r.TEAM_ID) if int(r.TEAM_ID) in valid_team_ids else None
                players[pid] = (pid, str(r.PLAYER_NAME), team_id, None)
    return list(players.values())


def _int(value: Any) -> int | None:
    return int(value) if pd.notna(value) else None


def stat_rows(player_log: pd.DataFrame) -> list[tuple[int, int, float | None, int | None, ...]]:
    return [
        (
            int(r.PLAYER_ID),
            int(r.GAME_ID),
            float(r.MIN) if pd.notna(r.MIN) else None,
            _int(r.PTS),
            _int(r.REB),
            _int(r.AST),
            _int(r.FG3M),
            _int(r.FG3A),
        )
        for r in player_log.itertuples(index=False)
    ]


# ---------- load ----------

def upsert(conn: sqlite3.Connection, table: str, columns: list[str], rows: list[tuple]) -> None:
    placeholders = ", ".join("?" for _ in columns)
    conn.executemany(
        f"INSERT OR REPLACE INTO {table} ({', '.join(columns)}) VALUES ({placeholders})", rows
    )


def load(season: str, path: Path | None = None) -> dict[str, int]:
    """Fetch everything for a season and upsert it. Returns row counts per table."""
    print(f"Loading NBA season {season} into {path or db_path()}")

    print("- teams (static list)")
    teams_raw = fetch_teams()
    teams = team_rows(teams_raw)
    team_ids = {t[0] for t in teams}

    print("- team game log")
    team_log = fetch_game_log(season, "T")
    print("- player game log")
    player_log = fetch_game_log(season, "P")
    print("- player index")
    index = fetch_player_index(season)

    if team_log.empty or player_log.empty:
        raise RuntimeError(f"nba_api returned no games for {season}. Has the season started?")

    games = game_rows(team_log)
    players = player_rows(index, player_log, team_ids)
    game_ids = {g[0] for g in games}
    stats = [s for s in stat_rows(player_log) if s[1] in game_ids]

    conn = connect(path)
    try:
        init_schema(conn)
        with conn:
            upsert(conn, "teams", ["id", "abbreviation", "name", "city"], teams)
            upsert(conn, "players", ["id", "full_name", "team_id", "position"], players)
            upsert(
                conn,
                "games",
                ["id", "date", "home_team_id", "away_team_id", "home_score", "away_score"],
                games,
            )
            upsert(
                conn,
                "player_game_stats",
                ["player_id", "game_id", "minutes", "points", "rebounds", "assists",
                 "threes_made", "threes_attempted"],
                stats,
            )
        counts = {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("teams", "players", "games", "player_game_stats")
        }
    finally:
        conn.close()

    for table, n in counts.items():
        print(f"  {table:<18} {n:>7,} rows")
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--season", default=current_season(), help="e.g. 2026-27")
    parser.add_argument("--db", type=Path, default=None, help="override data/nba.db")
    args = parser.parse_args(argv)
    load(args.season, args.db)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
