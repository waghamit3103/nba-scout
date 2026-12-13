"""The player report must show the right numbers and stand on its own as one file."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.db import connect, init_schema
from app.report import player_report


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "test.db"
    conn = connect(path)
    init_schema(conn)
    conn.execute("INSERT INTO teams VALUES (1, 'DET', 'Detroit Pistons', 'Detroit')")
    conn.executemany(
        "INSERT INTO players VALUES (?, ?, ?, 'G')",
        [(1, "Cade Cunningham", 1), (2, "Rookie Bench", 1), (3, "Jaden <Ivey>", None)],
    )
    conn.executemany(
        "INSERT INTO games VALUES (?, ?, 1, 1, 100, 90)",
        [(g, f"2026-10-{g:02d}") for g in range(1, 11)],
    )
    # Cade: 20 points in games 1-5, 30 in games 6-10, so season 25.0 and last five 30.0.
    conn.executemany(
        "INSERT INTO player_game_stats VALUES (1, ?, 34.0, ?, 5, 8, 2, 5)",
        [(g, 20 if g <= 5 else 30) for g in range(1, 11)],
    )
    conn.execute("INSERT INTO player_game_stats VALUES (3, 1, 20.0, 12, 3, 4, 1, 2)")
    conn.commit()
    conn.close()
    return path


def test_report_has_numbers_and_embedded_chart(db: Path, tmp_path: Path) -> None:
    result = player_report("Cade Cunningham", out_dir=tmp_path / "out", path=db)
    page = Path(result["report"]).read_text()
    assert result["games"] == 10
    assert Path(result["report"]).name == "cade-cunningham-report.html"
    assert "<td>Points</td><td>25.0</td><td>30.0</td><td>+5.0</td>" in page
    assert "<td>Three-point %</td><td>40.0%</td><td>40.0%</td><td>0.0%</td>" in page
    assert "Scoring over the last 5 games is up (30.0 a game)" in page
    assert "data:image/png;base64,iVBORw0KGgo" in page
    assert "Small sample" not in page


def test_small_sample_note_and_escaped_name(db: Path, tmp_path: Path) -> None:
    page = Path(player_report("Jaden <Ivey>", out_dir=tmp_path, path=db)["report"]).read_text()
    assert "Small sample: only 1 game played" in page
    assert "Jaden &lt;Ivey&gt;" in page and "<Ivey>" not in page
    assert "Free agent" in page


@pytest.mark.parametrize(("name", "message"), [("Nobody", "No player"), ("Rookie Bench", "not played")])
def test_errors_write_nothing(db: Path, tmp_path: Path, name: str, message: str) -> None:
    out = tmp_path / "out"
    assert message in player_report(name, out_dir=out, path=db)["error"]
    assert not out.exists()
