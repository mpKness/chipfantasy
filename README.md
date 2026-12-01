## CHIPS FANTASY STATZ

Pulls weekly matchup results and player performance for a Yahoo Fantasy Football league and writes them to CSV.

### Setup

1. Install Python 3 and the dependencies:

   ```
   pip install -r requirements.txt
   ```

2. Create a Yahoo app at https://developer.yahoo.com/apps/ (Fantasy Sports read access) and set its redirect URI to `https://localhost/callback`.

3. Copy the example env file and fill in your app's client ID and secret:

   ```
   cp env.sh.example env.sh
   ```

4. Load the env vars into your shell (do this in every new terminal):

   ```
   source env.sh
   ```

5. The first run opens a Yahoo login page. Approve it, then paste the full redirect URL back into the terminal. The token is saved to `yahoo_token.json` and reused after that.

`env.sh` and `yahoo_token.json` hold your secrets and are gitignored. Never commit them.

### Commands

Get weekly summary of matchups. Makes one csv that is the team matchups, and one csv that is a list of all players that were on teams in the league that week:

`python main.py --week 17`

Export several weeks at once into one combined matchups CSV and one combined players CSV (each row keeps its `week` column):

`python main.py --weeks 1-17`
`python main.py --weeks 1,3,5-8`

Export the whole season. Reads the league's start/end week from Yahoo and stops at the current week if the season is still going. Writes `yahoo_season_<year>.csv` and `yahoo_season_<year>_players.csv`:

`python main.py --season`

If a week still fails after retries, the run keeps going, writes what it got, and prints the `--weeks` command to re-run just the missing weeks.

Options:

- `--league-key 449.l.979792` pulls a different league without editing env.sh
- `--matchups-out` / `--players-out` set the CSV file names
- `--dump` also saves the raw scoreboard JSON
- `--per-week` also writes the normal per-week CSVs during a `--weeks`/`--season` run
- `--delay 1.0` seconds to pause between Yahoo API calls (default 1.0)
- `--retries 5` retries per call when Yahoo rate limits or errors (429/5xx/999), with exponential backoff

### League keys

Set `YAHOO_LEAGUE_KEY` in env.sh to change which league the data is pulled from, then rerun `source env.sh`. If it isn't set, the script defaults to the 2025 league.

Yahoo gives a league a new ID every season, and the key also starts with that season's game number, so the key changes every year. To look up the right one, run:

```
python main.py --list-leagues
```

It prints each NFL season on your Yahoo account with its game number, then every league you're in with its full key (for example `461.l.418123`). Copy the key for the season you want into `YAHOO_LEAGUE_KEY` or pass it with `--league-key`.

Both of these are for the Bottle Drop league:

- `461.l.418123` is fantasy football 2025
- `449.l.979792` is fantasy football 2024
