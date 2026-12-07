# nba-scout

An NBA scouting agent: ask questions in plain English ("who is the best three-point shooter off the bench this season?") and it answers from real NBA stats, like an analyst.

Work in progress, built milestone by milestone. See the roadmap below.

## Setup

Requires Python 3.11+.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Load the data (milestone 1)

```bash
python -m ingest.load_data              # current season
python -m ingest.load_data --season 2025-26
```

This builds `data/nba.db` (SQLite) with `teams`, `players`, `games` and `player_game_stats` for the regular season, pulled from stats.nba.com through [nba_api](https://github.com/swar/nba_api). Re-running it upserts, so it never duplicates rows. Set `NBA_DB_PATH` to use another location.

Note: stats.nba.com blocks many cloud and datacenter IPs, so run the ingest from your own machine.

## Tests

```bash
python -m pytest -v
```

The row-count checks (30 teams, 400+ players, thousands of player game rows) skip until `data/nba.db` exists.

## Roadmap

- [x] 1. Data ingestion
- [ ] 2. Agent core (Claude tool-use loop, run_sql, get_player_stats, compare_players)
- [ ] 3. Scouting reports with charts
- [ ] 4. Win probability model
- [ ] 5. Eval suite
- [ ] 6. FastAPI web app
- [ ] 7. Docker and Cloud Run deploy
