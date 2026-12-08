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

#### Starters: actual vs projected points

Every run also writes a starters CSV (`yahoo_week_17_starters.csv`, `yahoo_weeks_1-17_starters.csv`, `yahoo_season_<...>_starters.csv`) with one row per starter per week:

`week, matchup_index, team_name, opponent_name, roster_slot, player_name, nfl_team, primary_pos, projected_points, points, points_vs_projected, beat_projection`

`points_vs_projected` is actual minus projected (positive means the player beat his projection), and `beat_projection` is 1 or 0. Bench and IR players are left out. The players CSV also gets `projected_points` and `points_vs_projected` columns, and the matchups CSV gets `team1_projected` / `team2_projected` at the end.

In web mode the numbers come from the Proj and Fan Pts columns on each matchup page, and the team projection is the "Orig Proj" line under the score. In API mode the team projection comes from the scoreboard; the per-player projection is filled in only if Yahoo includes it in the roster stats response, otherwise that column is blank and the run prints how many are missing.

If a week still fails after retries, the run keeps going, writes what it got, and prints the `--weeks` command to re-run just the missing weeks.

Options:

- `--league-key 449.l.979792` pulls a different league without editing env.sh
- `--matchups-out` / `--players-out` / `--starters-out` set the CSV file names
- `--dump` also saves the raw scoreboard JSON
- `--per-week` also writes the normal per-week CSVs during a `--weeks`/`--season` run
- `--delay 1.0` seconds to pause between Yahoo API calls (default 1.0)
- `--retries 5` retries per call when Yahoo rate limits or errors (429/5xx/999), with exponential backoff

### Web mode (while the API is blocked)

Yahoo is refusing API calls until the app is approved under its new access program. Until then, `--source web` reads the same data from the Bottle Drop league pages on the Yahoo website, signed in as you, and writes the same CSV files. Every command above works with it (except `--list-leagues`):

```
python main.py --week 1 --source web
python main.py --weeks 1-13 --source web
python main.py --season --source web
```

It logs in with your browser's cookie, never your password. One-time setup (repeat whenever it says the cookie expired):

1. `pip install -r requirements.txt` (adds BeautifulSoup).
2. In Chrome or Edge, open https://football.fantasysports.yahoo.com/f1/199661 while signed in.
3. Press F12, click the **Network** tab, then press F5 to reload.
4. Click the first row in the list (named `199661`). Under **Headers**, scroll to **Request Headers** and find `Cookie:`. Right-click its value and copy it (it's long, starting with something like `A1=` or `B=`).
5. In the repo folder, create a file named `yahoo_cookie.txt` and paste the value into it as one line. Save.

`yahoo_cookie.txt` acts as your Yahoo login, so it's gitignored. Don't share it.

Web-mode options:

- `--league-id 199661` the number in the league URL (default 199661, or set `YAHOO_LEAGUE_ID`)
- `--cookie-file path` if the cookie lives somewhere other than `yahoo_cookie.txt`
- `--save-html` also saves each page it reads into `web_pages/` (send these if the parser breaks)
- Set `YAHOO_SOURCE=web` to make web mode the default, so you can leave off `--source web`

`--season` in web mode writes `yahoo_season_199661.csv`, using the league ID instead of the year. Team and player keys come out in the same format as the API (`470.l.199661.t.8`, `470.p.33389`). Once Yahoo approves the app, drop `--source web` to go back to the API.

To check the parser without hitting Yahoo: `python -m unittest discover tests`

### Draft grades

Rates how well each manager drafted, using the same cookie as web mode:

```
python draft.py
python draft.py --include-keepers
```

It reads the league's Draft Results page and every player's season fantasy points from the Players page (about 25 page loads, under a minute), prints a table of grades and writes:

- `yahoo_draft_2026_picks.csv`: one row per pick with round, team, player, season points, value, expected value, surplus and a verdict (steal, good, fair, reach, bust).
- `yahoo_draft_2026_grades.csv`: one row per team with its rank, letter grade, draft score, steals and busts, and its best and worst pick.

How a pick is scored:

1. **Season points**: what the player has scored this season, whoever has him now. That rates the pick, not later trades, drops or lineup calls.
2. **Value**: points above replacement level at his position, never below zero (a bust can be cut for a waiver pickup). Replacement level is the best player who wouldn't start for anyone if all 12 teams filled QB, 2 RB, 2 WR, TE, W/R/T, K and DEF from the season's top scorers. This is what makes a 250-point QB in a 1-QB league worth less than a 250-point RB.
3. **Expected value**: what picks in that slot actually returned in this draft, as a smooth curve that only goes down from pick 1 to the last pick.
4. **Surplus** = value minus expected value. A team's **draft score** is the sum of its picks' surplus, and the letter grade comes from how far that score is above or below the league average.

Keepers are flagged and listed (with their own `keeper_surplus` column) but left out of the draft score, because they weren't picked on draft day. Add `--include-keepers` to count them.

Things it doesn't account for: points lost to injury count against the pick (the player didn't produce for you), and it uses season totals, so run it again after the season for final grades. Options: `--year 2026`, `--league-id`, `--cookie-file`, `--save-html`, `--picks-out`, `--grades-out`.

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
