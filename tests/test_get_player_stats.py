"""get_player_stats must average the right games and handle bad or vague names."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.db import connect, init_schema
from app.tools import get_player_stats


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "test.db"
    conn = connect(path)
    init_schema(conn)
    conn.execute("INSERT INTO teams VALUES (1, 'DET', 'Detroit Pistons', 'Detroit')")
    conn.execute("INSERT INTO teams VALUES (2, 'BOS', 'Boston Celtics', 'Boston')")
    conn.executemany(
        "INSERT INTO players VALUES (?, ?, ?, 'G')",
        [(1, "Cade Cunningham", 1), (2, "Jalen Williams", 2), (3, "Grant Williams", 2), (4, "Rookie Bench", 1)],
    )
    conn.executemany(
        "INSERT INTO games VALUES (?, ?, 1, 2, 100, 90)",
        [(1, "2026-10-21"), (2, "2026-10-23"), (3, "2026-10-25")],
    )
    # Cade: 20, 30, 40 points; 1/4, 2/4, 3/4 from three.
    conn.executemany(
        "INSERT INTO player_game_stats VALUES (1, ?, 34.0, ?, 5, 8, ?, 4)",
        [(1, 20, 1), (2, 30, 2), (3, 40, 3)],
    )
    conn.commit()
    conn.close()
    return path


def test_season_averages(db: Path) -> None:
    result = get_player_stats("Cade Cunningham", path=db)
    assert result["player"] == "Cade Cunningham"
    assert result["team"] == "DET"
    assert result["games"] == 3
    assert result["span"] == "season"
    assert result["per_game"]["points"] == 30.0
    assert result["per_game"]["three_pct"] == 0.5


def test_last_n_uses_most_recent_games(db: Path) -> None:
    result = get_player_stats("Cade Cunningham", last_n=2, path=db)
    assert result["games"] == 2
    assert result["per_game"]["points"] == 35.0
    assert result["span"] == "last 2 games"


def test_name_is_case_insensitive_and_partial(db: Path) -> None:
    assert get_player_stats("cade cunningham", path=db)["player"] == "Cade Cunningham"
    assert get_player_stats("Cunningham", path=db)["player"] == "Cade Cunningham"


def test_ambiguous_name_returns_candidates(db: Path) -> None:
    result = get_player_stats("Williams", path=db)
    assert "error" in result
    assert result["candidates"] == ["Grant Williams", "Jalen Williams"]


def test_unknown_player_and_bad_input(db: Path) -> None:
    assert "No player" in get_player_stats("Michael Jordan", path=db)["error"]
    assert "error" in get_player_stats("   ", path=db)
    assert "error" in get_player_stats("Cade Cunningham", last_n=0, path=db)


def test_player_with_no_games(db: Path) -> None:
    result = get_player_stats("Rookie Bench", path=db)
    assert result["games"] == 0
    assert result["per_game"] == {}


def test_missing_database_returns_error(tmp_path: Path) -> None:
    assert "not found" in get_player_stats("Cade", path=tmp_path / "missing.db")["error"]
