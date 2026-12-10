"""compare_players must line players up, pick stat leaders, and report bad names."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.db import connect, init_schema
from app.tools import compare_players


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "test.db"
    conn = connect(path)
    init_schema(conn)
    conn.execute("INSERT INTO teams VALUES (1, 'DET', 'Detroit Pistons', 'Detroit')")
    conn.executemany(
        "INSERT INTO players VALUES (?, ?, 1, 'G')",
        [(1, "Cade Cunningham"), (2, "Jaden Ivey"), (3, "Jalen Duren"), (4, "Jalen Williams")],
    )
    conn.executemany(
        "INSERT INTO games VALUES (?, ?, 1, 1, 100, 90)",
        [(1, "2026-10-21"), (2, "2026-10-23")],
    )
    # (player, game, points, rebounds, assists, threes made, threes attempted)
    rows = [
        (1, 1, 30, 5, 9, 2, 6), (1, 2, 20, 5, 7, 2, 6),
        (2, 1, 20, 3, 2, 1, 4), (2, 2, 30, 3, 2, 3, 4),
        (3, 1, 12, 14, 2, 0, 0), (3, 2, 14, 10, 2, 0, 0),
    ]
    conn.executemany(
        "INSERT INTO player_game_stats VALUES (?, ?, 30.0, ?, ?, ?, ?, ?)", rows
    )
    conn.commit()
    conn.close()
    return path


def test_compares_players_and_picks_leaders(db: Path) -> None:
    result = compare_players(["Cade Cunningham", "Jaden Ivey", "Jalen Duren"], path=db)
    assert [p["player"] for p in result["players"]] == ["Cade Cunningham", "Jaden Ivey", "Jalen Duren"]
    assert result["span"] == "season"
    assert result["leaders"]["assists"] == "Cade Cunningham"
    assert result["leaders"]["rebounds"] == "Jalen Duren"
    assert result["leaders"]["three_pct"] == "Jaden Ivey"
    # Cade and Ivey both average 25 points.
    assert result["leaders"]["points"] == "Cade Cunningham / Jaden Ivey"


def test_last_n_applies_to_every_player(db: Path) -> None:
    result = compare_players(["Cade Cunningham", "Jaden Ivey"], last_n=1, path=db)
    assert result["span"] == "last 1 games"
    assert result["leaders"]["points"] == "Jaden Ivey"


def test_bad_and_ambiguous_names_are_reported(db: Path) -> None:
    result = compare_players(["Cade Cunningham", "Jalen", "Nobody Here"], path=db)
    assert set(result["problems"]) == {"Jalen", "Nobody Here"}
    assert result["problems"]["Jalen"]["candidates"] == ["Jalen Duren", "Jalen Williams"]


def test_player_with_no_games_has_no_leads(db: Path) -> None:
    result = compare_players(["Cade Cunningham", "Jalen Williams"], path=db)
    assert "Jalen Williams" not in result["leaders"].values()


@pytest.mark.parametrize(
    "names",
    [["Cade Cunningham"], [], ["a", "b", "c", "d", "e", "f"], ["Cade Cunningham", "cade cunningham"]],
)
def test_wrong_number_or_duplicate_names(db: Path, names: list[str]) -> None:
    assert "error" in compare_players(names, path=db)
