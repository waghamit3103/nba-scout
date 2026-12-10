# nba-scout

I wanted something I could ask basketball questions in plain English, like "who's the best three-point shooter off the bench this year?" or "give me a scouting report on the Pistons", and get a real answer backed by actual numbers instead of vibes. So I'm building it.

The idea: an agent that pulls current-season NBA stats, writes its own SQL against them, runs the math, and answers like an analyst would (with a chart when that helps). Along the way I'm also training a small win probability model, writing an eval suite to keep the agent honest, and deploying the whole thing to the cloud.

It's early. Right now it just loads the data.

## Getting it running

You'll need Python 3.11 or newer.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Then pull this season's stats:

```bash
python -m ingest.load_data
```

That hits stats.nba.com through [nba_api](https://github.com/swar/nba_api) and builds `data/nba.db`, a SQLite file with teams, players, games, and every player's box score line. It takes a few seconds. You can run it as often as you want; it updates rows in place instead of piling up duplicates. Want a different season? `python -m ingest.load_data --season 2025-26`.

One gotcha I hit: stats.nba.com blocks a lot of cloud and datacenter IPs, so run the ingest from your own laptop.

## Ask the agent (milestone 2)

```bash
ant auth login   # or set ANTHROPIC_API_KEY
python -m app.agent "Who shoots threes better, Cade Cunningham or Jalen Brunson?"
```

Claude answers by calling three tools over `data/nba.db`: `get_player_stats`, `compare_players` and a read-only `run_sql`.

## Tests

```bash
python -m pytest -v
```

A few of the tests check the real database (30 teams, 400+ players, thousands of box score rows), so they'll skip until you've run the ingest.

## What's next

- [x] Load the data
- [ ] The agent itself: Claude with a few tools (SQL, player lookup, player comparison) and a command-line chat
- [ ] Scouting reports with a chart
- [ ] Win probability model
- [ ] Evals, so I know when I break something
- [ ] A simple web page to chat with it
- [ ] Docker + Cloud Run, deployed on every push
