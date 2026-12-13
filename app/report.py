"""One-page player scouting report: season vs recent averages plus the trend chart, as one HTML file."""

from __future__ import annotations

import base64
import html
from pathlib import Path
from typing import Any

from app.charts import CHART_DIR, player_trend_chart
from app.tools import get_player_stats

RECENT_GAMES = 5
SMALL_SAMPLE = 10

# (key in per_game, label, how to show it)
ROWS = [
    ("minutes", "Minutes", "{:.1f}"),
    ("points", "Points", "{:.1f}"),
    ("rebounds", "Rebounds", "{:.1f}"),
    ("assists", "Assists", "{:.1f}"),
    ("threes_made", "Threes made", "{:.1f}"),
    ("threes_attempted", "Threes attempted", "{:.1f}"),
    ("three_pct", "Three-point %", "{:.1%}"),
]

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
  body {{ font-family: -apple-system, "Segoe UI", sans-serif; color: #191919; max-width: 820px; margin: 32px auto; padding: 0 16px; }}
  h1 {{ margin-bottom: 4px; }}
  .sub {{ color: #666666; margin-top: 0; }}
  .note {{ background: #f9f9f9; border-left: 3px solid #c2c2c2; padding: 8px 12px; }}
  table {{ border-collapse: collapse; margin: 16px 0; min-width: 420px; }}
  th, td {{ padding: 6px 14px; border-bottom: 1px solid #e7e7e7; text-align: right; }}
  th:first-child, td:first-child {{ text-align: left; }}
  th {{ color: #666666; font-weight: 600; }}
  img {{ width: 100%; }}
</style>
</head>
<body>
<h1>{player}</h1>
<p class="sub">{team} &middot; {games} games this season</p>
<p>{summary}</p>
{note}
<table>
<tr><th>Per game</th><th>Season</th><th>Last {recent}</th><th>Change</th></tr>
{rows}
</table>
<img src="data:image/png;base64,{chart}" alt="{player} points by game with a {recent}-game average">
</body>
</html>
"""


def fmt(value: float | None, pattern: str) -> str:
    return "-" if value is None else pattern.format(value)


def change(season: float | None, recent: float | None, pattern: str) -> str:
    if season is None or recent is None:
        return "-"
    diff = recent - season
    return ("+" if diff > 0 else "") + pattern.format(diff)


def summary_line(player: str, season: dict[str, Any], recent: dict[str, Any]) -> str:
    """One sentence on scoring: season average and whether the last few games are up or down."""
    diff = recent["points"] - season["points"]
    trend = "steady" if abs(diff) < 2 else ("up" if diff > 0 else "down")
    return (
        f"{player} averages {season['points']:.1f} points, {season['rebounds']:.1f} rebounds and "
        f"{season['assists']:.1f} assists. Scoring over the last {RECENT_GAMES} games is {trend} "
        f"({recent['points']:.1f} a game)."
    )


def player_report(name: str, out_dir: Path = CHART_DIR, path: Path | None = None) -> dict[str, Any]:
    """Write a self-contained HTML report for one player and return where it went."""
    season = get_player_stats(name, path=path)
    if "error" in season:
        return season
    if not season["games"]:
        return {"error": f"{season['player']} has not played a game yet."}
    recent = get_player_stats(season["player"], last_n=RECENT_GAMES, path=path)

    chart = player_trend_chart(season["player"], window=RECENT_GAMES, out_dir=out_dir, path=path)
    if "error" in chart:
        return chart
    chart_png = Path(chart["chart"])

    s, r = season["per_game"], recent["per_game"]
    rows = "\n".join(
        f"<tr><td>{label}</td><td>{fmt(s.get(k), p)}</td><td>{fmt(r.get(k), p)}</td>"
        f"<td>{change(s.get(k), r.get(k), p)}</td></tr>"
        for k, label, p in ROWS
    )
    note = ""
    if season["games"] < SMALL_SAMPLE:
        played = f'{season["games"]} game{"" if season["games"] == 1 else "s"}'
        note = f'<p class="note">Small sample: only {played} played, so treat these numbers with care.</p>'

    player = html.escape(season["player"])
    page = PAGE.format(
        title=f"{player} scouting report",
        player=player,
        team=html.escape(season["team"] or "Free agent"),
        games=season["games"],
        summary=html.escape(summary_line(season["player"], s, r)),
        note=note,
        recent=RECENT_GAMES,
        rows=rows,
        chart=base64.b64encode(chart_png.read_bytes()).decode("ascii"),
    )
    report_path = chart_png.with_name(chart_png.name.replace("-points.png", "-report.html"))
    report_path.write_text(page, encoding="utf-8")
    return {"report": str(report_path), "player": season["player"], "games": season["games"]}
