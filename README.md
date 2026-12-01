## CHIPS FANTASY STATZ

### Commands

Get weekly summary of matchups, makes one csv that is the team matchups, and once csv that is a list of all players that were on teams in the league that week
`python main.py --week 17`

Export several weeks at once into one combined matchups CSV and one combined players CSV (each row keeps its `week` column)
`python main.py --weeks 1-17`
`python main.py --weeks 1,3,5-8`

Export the whole season. Reads the league's start/end week from Yahoo and stops at the current week if the season is still going. Writes `yahoo_season_<year>.csv` and `yahoo_season_<year>_players.csv`
`python main.py --season`

Useful extras
- `--per-week` also writes the normal per-week CSVs during a multi-week run
- `--delay 1.0` seconds to pause between Yahoo API calls (default 1.0)
- `--retries 5` retries per call when Yahoo rate limits or errors (429/5xx/999), with exponential backoff
- If a week still fails after retries, the run keeps going, writes what it got, and prints the `--weeks` command to re-run just the missing weeks

### env vars
command to load env vars into console
`source env.sh`

update `YAHOO_LEAGUE_KEY` to change which league the data is pulled from. To change the league being pulled from just change the value in env.sh and then rerun source command

both of these are for bottle drop league
461.l.418123 is fantasy football 2025
449.l.979792 is fantasy football 2024