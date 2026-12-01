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

Options:

- `--league-key 449.l.979792` pulls a different league without editing env.sh
- `--matchups-out` / `--players-out` set the CSV file names
- `--dump` also saves the raw scoreboard JSON

### League keys

Set `YAHOO_LEAGUE_KEY` in env.sh to change which league the data is pulled from, then rerun `source env.sh`. If it isn't set, the script defaults to the 2025 league.

Both of these are for the Bottle Drop league:

- `461.l.418123` is fantasy football 2025
- `449.l.979792` is fantasy football 2024
