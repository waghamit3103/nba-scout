"""Milestone 1 checks: transforms work offline, and the built database has sane row counts."""

from __future__ import annotations

import datetime as dt
import sqlite3

import pandas as pd
import pytest

from app.db import db_path
from ingest.load_data import current_season, game_rows, player_rows, stat_rows


# ---------- offline unit tests ----------

def test_current_season_rolls_over_in_october() -> None:
    assert current_season(dt.date(2026, 12, 7)) == "2026-27"
    assert current_season(dt.date(2027, 3, 1)) == "2026-27"
    assert current_season(dt.date(2027, 10, 1)) == "2027-28"


def test_game_rows_pairs_home_and_away() -> None:
    log = pd.DataFrame(
        {
            "GAME_ID": ["0022600001", "0022600001"],
            "GAME_DATE": ["2026-10-20", "2026-10-20"],
            "TEAM_ID": [1610612765, 1610612738],
            "MATCHUP": ["DET @ BOS", "BOS vs. DET"],
            "PTS": [101, 110],
        }
    )
    assert game_rows(log) == [(22600001, "2026-10-20", 1610612738, 1610612765, 110, 101)]


def test_player_rows_adds_players_missing_from_index() -> None:
    index = pd.DataFrame(
        {"PERSON_ID": [1], "PLAYER_FIRST_NAME": ["A"], "PLAYER_LAST_NAME": ["One"],
         "TEAM_ID": [10], "POSITION": ["G"]}
    )
    log = pd.DataFrame(
        {"PLAYER_ID": [1, 2], "PLAYER_NAME": ["A One", "B Two"], "TEAM_ID": [10, 10],
         "GAME_DATE": ["2026-10-20", "2026-10-20"]}
    )
    rows = sorted(player_rows(index, log, {10}))
    assert rows == [(1, "A One", 10, "G"), (2, "B Two", 10, None)]


def test_stat_rows_maps_columns() -> None:
    log = pd.DataFrame(
        {"PLAYER_ID": [1], "GAME_ID": ["0022600001"], "MIN": [34.0], "PTS": [27],
         "REB": [5], "AST": [8], "FG3M": [4], "FG3A": [9]}
    )
    assert stat_rows(log) == [(1, 22600001, 34.0, 27, 5, 8, 4, 9)]


# ---------- acceptance: row counts in the real database ----------

@pytest.fixture(scope="module")
def conn() -> sqlite3.Connection:
    path = db_path()
    if not path.exists():
        pytest.skip(f"{path} not found; run `python -m ingest.load_data` first")
    connection = sqlite3.connect(path)
    yield connection
    connection.close()


def count(conn: sqlite3.Connection, sql: str) -> int:
    return conn.execute(sql).fetchone()[0]


def test_thirty_teams(conn: sqlite3.Connection) -> None:
    assert count(conn, "SELECT COUNT(*) FROM teams") == 30


def test_at_least_400_players(conn: sqlite3.Connection) -> None:
    assert count(conn, "SELECT COUNT(*) FROM players") >= 400


def test_thousands_of_player_game_rows(conn: sqlite3.Connection) -> None:
    assert count(conn, "SELECT COUNT(*) FROM player_game_stats") >= 2000


def test_games_have_both_teams_and_scores(conn: sqlite3.Connection) -> None:
    assert count(conn, "SELECT COUNT(*) FROM games") > 0
    assert count(
        conn,
        "SELECT COUNT(*) FROM games WHERE home_team_id IS NULL OR away_team_id IS NULL "
        "OR home_team_id = away_team_id",
    ) == 0


def test_every_stat_row_links_to_a_player_and_game(conn: sqlite3.Connection) -> None:
    orphans = count(
        conn,
        "SELECT COUNT(*) FROM player_game_stats s "
        "LEFT JOIN players p ON p.id = s.player_id LEFT JOIN games g ON g.id = s.game_id "
        "WHERE p.id IS NULL OR g.id IS NULL",
    )
    assert orphans == 0
