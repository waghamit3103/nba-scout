"""Trend charts must use the right games and write a real PNG."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.charts import game_log, player_trend_chart, rolling_average
from app.db import connect, init_schema


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "test.db"
    conn = connect(path)
    init_schema(conn)
    conn.execute("INSERT INTO teams VALUES (1, 'DET', 'Detroit Pistons', 'Detroit')")
    conn.executemany(
        "INSERT INTO players VALUES (?, ?, 1, 'G')", [(1, "Cade Cunningham"), (2, "Rookie Bench")]
    )
    # Inserted out of date order on purpose.
    games = [(3, "2026-10-25"), (1, "2026-10-21"), (2, "2026-10-23")]
    conn.executemany("INSERT INTO games VALUES (?, ?, 1, 1, 100, 90)", games)
    points = {1: 20, 2: 30, 3: 40}
    conn.executemany(
        "INSERT INTO player_game_stats VALUES (1, ?, 34.0, ?, 5, 8, 2, 6)",
        [(g, points[g]) for g, _ in games],
    )
    conn.commit()
    conn.close()
    return path


def test_rolling_average() -> None:
    assert rolling_average([10, 20, 30, 40], window=2) == [10, 15, 25, 35]
    assert rolling_average([], window=3) == []


def test_game_log_is_in_date_order(db: Path) -> None:
    log = game_log("Cade Cunningham", "points", path=db)
    assert log["dates"] == ["2026-10-21", "2026-10-23", "2026-10-25"]
    assert log["values"] == [20, 30, 40]


def test_chart_is_written(db: Path, tmp_path: Path) -> None:
    result = player_trend_chart("cade", window=2, out_dir=tmp_path / "charts", path=db)
    chart = Path(result["chart"])
    assert chart.name == "cade-cunningham-points.png"
    assert chart.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert result["games"] == 3
    assert result["season_average"] == 30.0
    assert result["latest_average"] == 35.0


@pytest.mark.parametrize(
    ("name", "stat", "message"),
    [
        ("Cade Cunningham", "steals", "stat must be"),
        ("Nobody", "points", "No player"),
        ("Rookie Bench", "points", "not played"),
    ],
)
def test_bad_requests_return_errors(db: Path, tmp_path: Path, name: str, stat: str, message: str) -> None:
    result = player_trend_chart(name, stat=stat, out_dir=tmp_path, path=db)
    assert message in result["error"]
    assert not list(tmp_path.glob("*.png"))
