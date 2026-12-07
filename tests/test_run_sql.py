"""run_sql must answer SELECTs and refuse everything else."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.db import connect, init_schema
from app.tools import check_select, run_sql


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "test.db"
    conn = connect(path)
    init_schema(conn)
    conn.execute("INSERT INTO teams VALUES (1, 'DET', 'Detroit Pistons', 'Detroit')")
    conn.executemany(
        "INSERT INTO players VALUES (?, ?, 1, 'G')",
        [(i, f"Player {i}") for i in range(1, 6)],
    )
    conn.commit()
    conn.close()
    return path


def test_select_returns_columns_and_rows(db: Path) -> None:
    result = run_sql("SELECT id, full_name FROM players WHERE id <= 2 ORDER BY id", path=db)
    assert result["columns"] == ["id", "full_name"]
    assert result["rows"] == [[1, "Player 1"], [2, "Player 2"]]
    assert result["truncated"] is False


def test_with_clause_and_trailing_semicolon_are_fine(db: Path) -> None:
    result = run_sql("WITH p AS (SELECT * FROM players) SELECT COUNT(*) FROM p;", path=db)
    assert result["rows"] == [[5]]


def test_rows_are_capped(db: Path) -> None:
    result = run_sql("SELECT id FROM players", max_rows=3, path=db)
    assert result["row_count"] == 3
    assert result["truncated"] is True


@pytest.mark.parametrize(
    "query",
    [
        "DELETE FROM players",
        "DROP TABLE players",
        "UPDATE players SET full_name = 'x'",
        "INSERT INTO teams VALUES (2, 'BOS', 'Boston Celtics', 'Boston')",
        "SELECT 1; DROP TABLE players",
        "PRAGMA table_info(players)",
        "ATTACH DATABASE 'other.db' AS other",
        "",
    ],
)
def test_non_select_is_refused(db: Path, query: str) -> None:
    assert "error" in run_sql(query, path=db)
    assert run_sql("SELECT COUNT(*) FROM players", path=db)["rows"] == [[5]]


def test_comments_cannot_hide_a_second_statement() -> None:
    with pytest.raises(ValueError):
        check_select("SELECT 1 -- harmless\n; DELETE FROM players")


def test_bad_sql_returns_error_instead_of_raising(db: Path) -> None:
    assert "SQL error" in run_sql("SELECT nope FROM players", path=db)["error"]


def test_missing_database_returns_error(tmp_path: Path) -> None:
    assert "not found" in run_sql("SELECT 1", path=tmp_path / "missing.db")["error"]
