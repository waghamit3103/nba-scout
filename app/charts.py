"""Charts for scouting reports. Each function writes a PNG and returns where it went."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")  # draw to files, never open a window
import matplotlib.pyplot as plt  # noqa: E402

from app.db import REPO_ROOT  # noqa: E402
from app.tools import MAX_CANDIDATES, find_players, open_read_only  # noqa: E402

CHART_DIR = REPO_ROOT / "charts"
STATS = ("points", "rebounds", "assists", "threes_made", "minutes")

# Colors from one blue ramp: light bars for single games, dark line for the trend.
BAR_COLOR = "#9dc8f7"
LINE_COLOR = "#1757ac"
INK = "#191919"
MUTED_INK = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"


def rolling_average(values: list[float], window: int) -> list[float]:
    """Average of each value and the ones before it, up to `window` values."""
    out = []
    for i in range(len(values)):
        recent = values[max(0, i - window + 1) : i + 1]
        out.append(sum(recent) / len(recent))
    return out


def game_log(name: str, stat: str, path: Path | None = None) -> dict[str, Any]:
    """One player's value of `stat` in every game this season, oldest first."""
    if stat not in STATS:
        return {"error": f"stat must be one of {', '.join(STATS)}."}
    try:
        conn = open_read_only(path)
    except FileNotFoundError as exc:
        return {"error": str(exc)}
    try:
        matches = find_players(conn, name.strip())
        if not matches:
            return {"error": f"No player matches '{name}'."}
        if len(matches) > 1:
            names = [m[1] for m in matches[:MAX_CANDIDATES]]
            return {"error": f"'{name}' matches several players; use the full name.", "candidates": names}
        player_id, full_name, team = matches[0]
        rows = conn.execute(
            f"SELECT g.date, s.{stat} FROM player_game_stats s JOIN games g ON g.id = s.game_id "
            "WHERE s.player_id = ? ORDER BY g.date",
            (player_id,),
        ).fetchall()
    finally:
        conn.close()
    return {
        "player": full_name,
        "team": team,
        "dates": [r[0] for r in rows],
        "values": [r[1] or 0 for r in rows],
    }


def player_trend_chart(
    name: str,
    stat: str = "points",
    window: int = 5,
    out_dir: Path = CHART_DIR,
    path: Path | None = None,
) -> dict[str, Any]:
    """Bar per game plus a rolling average line, saved as a PNG."""
    log = game_log(name, stat, path=path)
    if "error" in log:
        return log
    if not log["values"]:
        return {"error": f"{log['player']} has not played a game yet."}

    values, label = log["values"], stat.replace("_", " ")
    games = list(range(1, len(values) + 1))
    trend = rolling_average(values, window)

    fig, ax = plt.subplots(figsize=(8, 4), dpi=150)
    ax.bar(games, values, width=0.7, color=BAR_COLOR, label=f"{label.capitalize()} per game")
    ax.plot(games, trend, color=LINE_COLOR, linewidth=2, label=f"{window}-game average")
    ax.set_title(f"{log['player']} ({log['team']}): {label} by game", loc="left", color=INK, fontsize=12)
    ax.set_xlabel("Game this season", color=MUTED_INK)
    ax.set_ylabel(label.capitalize(), color=MUTED_INK)
    ax.set_xlim(0.4, len(values) + 0.6)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=MUTED_INK, length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)
    ax.legend(frameon=False, loc="upper left", labelcolor=MUTED_INK, ncols=2)
    ax.set_ylim(0, max(values) * 1.2 or 1)
    fig.tight_layout()

    out_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", log["player"].lower()).strip("-")
    chart_path = out_dir / f"{slug}-{stat}.png"
    fig.savefig(chart_path)
    plt.close(fig)

    return {
        "chart": str(chart_path),
        "player": log["player"],
        "games": len(values),
        "season_average": round(sum(values) / len(values), 1),
        "latest_average": round(trend[-1], 1),
    }
