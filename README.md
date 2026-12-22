## CHIPS FANTASY STATZ

Pulls weekly matchup results and player performance for a Yahoo Fantasy Football league and writes them to CSV.

**New here?** Start with [CONTRIBUTING.md](CONTRIBUTING.md): setting it up on your own computer, pulling the latest week, publishing, and adding your own stats. Coding agents read [AGENTS.md](AGENTS.md) (Claude Code reads [CLAUDE.md](CLAUDE.md), which points to it).

While the Yahoo API is blocked, use [web mode](#web-mode-while-the-api-is-blocked) or the [web app](#web-app); the API setup below is only needed once Yahoo approves the app.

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

#### Unfinished and playoff games

A week pulled before or during its games is written with no winner, so it never shows up as a 0-0 tie. The matchups CSV has two columns at the end for this:

- `status`: `final`, `in_progress` (some starters still to play) or `not_started`. In web mode a matchup is final once every starter's game line reads "Final" (or he was on bye); with `--season`, weeks before the current week are always final. In API mode it's Yahoo's own matchup status.
- `is_playoffs`: 1 for playoff weeks. Bottle Drop's regular season is weeks 1-14 and the playoffs are weeks 15-17 (week 18 is unused), so by default week 15 on is playoffs. For another league, pass `--playoff-start-week N` or set `YAHOO_PLAYOFF_START_WEEK`. With `0`, API mode takes Yahoo's own flag and web mode guesses: the first week where some teams don't play (byes, eliminated teams) and every week after it.

`winner` is blank until the game is final, and `TIE` only for a real tie. The standings in the web app only count final, regular-season games. Refresh after the games to fill the week in.

#### Actual vs projected points

The players CSV has one row per rostered player per week, starters and bench together. Filter on `was_starter` (1 = in the starting lineup, 0 = bench/IR) to get just the starters. Each row has:

- `points`: what the player actually scored
- `projected_points`: what Yahoo projected for him that week
- `points_vs_projected`: actual minus projected (positive means he beat his projection)
- `beat_projection`: 1 or 0

The matchups CSV also has `team1_projected` / `team2_projected` at the end.

In web mode the numbers come from the Proj and Fan Pts columns on each matchup page, and the team projection is the "Orig Proj" line under the score. In API mode the team projection comes from the scoreboard; the per-player projection is filled in only if Yahoo includes it in the roster stats response, otherwise that column is blank and the run prints how many starters are missing it.

If a week still fails after retries, the run keeps going, writes what it got, and prints the `--weeks` command to re-run just the missing weeks.

Options:

- `--league-key 449.l.979792` pulls a different league without editing env.sh
- `--matchups-out` / `--players-out` set the CSV file names
- `--dump` also saves the raw scoreboard JSON
- `--per-week` also writes the normal per-week CSVs during a `--weeks`/`--season` run
- `--delay 1.0` seconds to pause between Yahoo API calls (default 1.0)
- `--retries 5` retries per call when Yahoo rate limits or errors (429/5xx/999), with exponential backoff

#### Points lost to injury

Any multi-week run (`--weeks` or `--season`) also writes `yahoo_<label>_injuries.csv`, one row per team ranked by how much it lost to injuries, and prints the ranking. To redo it from a players CSV you already have, without scraping again:

`python injuries.py yahoo_season_199661_players.csv`

How it works: Yahoo's pages only show each player's injury tag as of today (Lamar shows "IR" even on week 1, when he played), so past tags can't be trusted. Instead, for every rostered player who didn't play in a week his NFL team played, the script checks the NFL's own weekly roster status and injury report for that week (free [nflverse](https://github.com/nflverse/nflverse-data) files, downloaded into `nfl_data/`). It counts as an injury if he was on IR/PUP or listed Out, Doubtful, or Questionable and then sat. A backup who just didn't get in, or a suspension, doesn't count.

Each injured week is valued at that player's average in the weeks he did play. Team columns:

- `regulars_points_lost`: injured weeks of players the team started in at least half the weeks he played for them, times their average. This is the ranking.
- `regulars_weeks_missed`: how many of those weeks
- `all_points_lost` / `all_weeks_missed`: the same, counting bench players too
- `dead_lineup_spots`: times an injured player was left in the starting lineup
- `ir_slot_weeks`: player-weeks spent in the team's IR slot
- `injured_now`: players currently tagged IR / O / D / NA, from the latest week
- `biggest_losses`: the three injuries that cost the most
- `regulars_net_points_lost`: the same injured weeks, each valued at the player's average minus the replacement level at his position (the weekly average of the best players nobody would start, same as Transaction value). That's roughly what you lost after a waiver-level fill-in, instead of as if the spot scored zero.
- `wins_lost_to_injury` / `games_lost_to_injury`: losses where that week's net loss was bigger than the margin, e.g. `Wk 3 vs Trash Cans (L 88.1-94.0, 12.3 net lost)`

The players CSV (season, multi-week and single-week runs) gets `game_status` ("Bye", "Final W 24-19 @ Mia"), `status_now` (today's Yahoo tag), `was_injured` (1 = on IR or that week's NFL injury report, even if he played; blank for defenses and weeks the NFL data doesn't cover yet), `injury_status` ("IR", "Questionable (Hamstring)"), `missed_game` (1 = out injured) and `absence_reason` ("reserve list: IR", "injury report: Out (Knee)", "not on injury report", ...). If the NFL files can't be downloaded, the script estimates instead (out with 0 projection after having played earlier in the season, or in an IR slot) and marks those reasons "estimated".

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
- `--year 2024` reads a past season. Each season of a keeper league has its own league ID, so pass that season's `--league-id` too (find it under **League → History** on Yahoo; a past season's address is `football.fantasysports.yahoo.com/<year>/f1/<league ID>`). It also sets `--nfl-season`, for the injury reports. `draft.py` and `transactions.py` take the same `--year`. Past seasons' matchup pages don't list each player's NFL team and position, so the team comes from the player's game link and the position from his lineup slot, or for bench and flex players from the NFL rosters used for injuries.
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

In the web app, the Draft grades tab also shows **hits by round** (average surplus, and the share of steal/good picks and busts in each round, keepers left out) and **where each team's points came from** (see [Luck and lineups](#luck-and-lineups)).

Things it doesn't account for: points lost to injury count against the pick (the player didn't produce for you), and it uses season totals, so run it again after the season for final grades. Options: `--year 2026`, `--league-id`, `--cookie-file`, `--save-html`, `--picks-out`, `--grades-out`.

### Transaction value

Rates every waiver/free-agent pickup, drop and trade by what it actually brought each team, using the same cookie as web mode:

```
python main.py --season --source web     # if you haven't today: weekly rosters and points
python transactions.py
```

It reads the league's Transactions page (about 11 page loads) and the weekly rosters in `yahoo_season_199661_players.csv`. If that file isn't there it reads the season's matchup pages itself first. It prints a team table and the best pickups, and writes:

- `yahoo_transactions_2026.csv`: one row per player per team affected by a move (an add/drop is two rows, a trade is a row for each side), with the week, how many weeks he stayed, starts, started and bench points, value, and `value_for_team`.
- `yahoo_transactions_2026_teams.csv`: one row per team with its total, the pickup / drop / trade split, number of moves, points its pickups scored in the lineup, and its best and worst move.

In the web app, the Transactions tab also lists every **trade side by side** (what each team got, its value for them, and who won; even if the gap is under 1 point) and the **drops that came back to bite** (dropped players who then scored above replacement for the next team that started them).

How a move is scored:

1. **Stint**: the weeks the player sat on his new team's roster, from the week of the move (a move on Tuesday counts from that week's games) until he left. This comes from the weekly rosters, so it's exact even if he was dropped and picked up again later.
2. **Only started weeks count.** Bench points didn't help anyone.
3. **Value** = started points minus replacement level for his position in each start. Replacement level is the weekly average of the first players at each position who wouldn't start for any of the 12 teams (same lineup idea as draft grades; it prints the numbers, around 17 for QB, 10 for RB/WR, 7 for TE and DEF, 8 for K this season). A pickup you start who scores below that counts negative: a free agent was available who'd have done better.
4. **Per team**:
   - pickup: + value of the player you added, for you
   - drop: − the value the player you dropped gave the next team that started him. A dud you dropped counts 0, never a credit.
   - trade: + value of what you got (for you) − value of what you sent (for them). Trades are zero-sum.

   `total_value` is the sum, so a team that churned the wire and kept dropping players who then helped a rival can finish below a team that barely moved.

It only scores weeks that have been played: a game that hasn't gone final yet doesn't count. Options: `--year 2026`, `--players-csv`, `--league-id`, `--cookie-file`, `--save-html`, `--moves-out`, `--teams-out`.

### Luck and lineups

Reads the season CSVs `main.py` wrote and works out how lucky each team has been and how well it set its lineups. It doesn't load any Yahoo pages, so it runs in a second:

```
python main.py --season --source web     # if you haven't today
python insights.py
```

The web app runs it automatically at the end of every refresh. Only regular-season weeks that are over count (every game final or on a bye). Playoff weeks are left out: games marked `is_playoffs`, or, in older CSVs, any week with fewer games than a normal week. It prints a team table and writes:

- `yahoo_season_199661_luck.csv`: one row per team.
- `yahoo_season_199661_lineups.csv`: one row per team per week.
- `yahoo_season_199661_schedules.csv`: every team's record against every other team's schedule.
- `yahoo_season_199661_positions.csv`: started points per week at each position vs the league average.

How it's worked out:

1. **All-play record**: each week, your score against all 11 other scores. **Expected wins** = the share of teams you outscored, added up over the weeks. **Luck** = actual wins minus expected wins (ties count half). +2 means you've won two more games than your scores deserved.
2. **Schedule swap**: your record if you'd played another team's opponents, for every team (when that team played you, you play them instead). **Schedule luck** = actual wins minus your average over all 12 schedules. `best_schedule` / `worst_schedule` name the schedule that would have helped or hurt most.
3. **Close games** are decided by under 10 points, **blowouts** by 30 or more. `high_score_weeks` / `low_score_weeks` count weeks with the league's top or bottom score. `points_stdev` is how much your weekly score swings.
4. **Best lineup**: the most points your roster could have scored that week, starters and bench (not IR), filling the league's own lineup slots (read from the data: QB, 2 WR, 2 RB, TE, W/R/T, K, DEF) by each player's primary position. `bench_points_lost` is best minus started, and `lineup_efficiency` is started ÷ best.
5. **Best-lineup record** (`best_lineup_wins/losses/ties`): your real score plus what the best lineup would have added, against your opponent's real score. `wins_left_on_bench` is how many more wins that is, and `losses_lineup_cost` counts the losses the best lineup would have won. **Both at best** (`both_best_*`) pits both teams' best lineups against each other.
6. **Worst manager award**: `worst_manager_rank` 1 is the team with the most wins left on the bench (then lowest efficiency).
7. **Worst call** each week: the benched player who most outscored a starter he could have replaced (same position, or eligible for that flex slot).

If the draft picks CSV (`draft.py`) or the transactions CSV (`transactions.py`) is there too, it also writes:

- `yahoo_season_199661_sources.csv`: each team's started points split by how it got the player: **draft**, **keeper**, **pickup** or **trade**, going by the team's latest add or trade for him on or before that week (else the draft). Also how many of its drafted players are still on the roster, and its top drafted player, pickup and trade by started points.
- `yahoo_season_199661_trades.csv` (needs the transactions CSV): one row per trade, the two sides with what each got and its value for them (from `transactions.py`), the winner and the margin. A trade within 1 point is "Even".

It always writes `yahoo_season_199661_recap.csv` too, one row per team pulling everything together for the **Recaps** tab: final standing, then a league rank (1st = best) for each part of the season: the draft (`draft_score` from `draft.py`), moves (`total_value` from `transactions.py`), lineup calls (`lineup_efficiency`), injuries (net points lost, fewest = 1st) and luck. Ties share a rank. `strength` / `weakness` are its best and worst of those, and `summary` says it in a sentence ("Finished 3rd of 12 at 9-4, would have been 11-2 with the best lineup every week. Best at luck (3rd), worst at the draft (9th)."). It also has the team's MVP (most started points), best and worst week, best move and worst start/sit call. A part whose CSV isn't there (draft grades, transaction teams, injuries) is left blank.

It goes by each player's primary position, so a player Yahoo lets you play at two positions only counts at the first one. Options: `--league-id`, `--matchups-csv`, `--players-csv`, `--draft-picks-csv` (default `yahoo_draft_<year>_picks.csv`), `--transactions-csv` (default `yahoo_transactions_<year>.csv`), `--year`, `--luck-out`, `--lineups-out`, `--schedules-out`, `--positions-out`, `--sources-out`, `--trades-out`, `--draft-grades-csv`, `--transaction-teams-csv`, `--injuries-csv`, `--recap-out`.

### Playoffs and what-if seeding

Builds the playoff bracket and re-ranks the regular season a few other ways to see who got robbed. It only reads the CSVs (no Yahoo), and the web app runs it after `insights.py` at the end of every refresh (the **Playoffs** and **What if** tabs).

```
python insights.py      # the what-if rankings need its luck CSV
python playoffs.py
```

It writes:

- `yahoo_season_199661_bracket.csv`: one row per playoff-week game, plus a row for each first-round bye. Columns: `week`, `round` (Quarterfinal, Semifinal, Championship, 3rd place, 5th place, Consolation, Bye), `bracket` (`playoffs`, `placement`, `consolation`), both teams with their `seed` and points (higher seed first), `winner`, `loser`, `margin` and `status`. Before the playoffs start it holds the first round as it stands today, with status `projected`.
- `yahoo_season_199661_whatif.csv`: one row per team: `seed`, record and points, `made_playoffs`, `playoff_result` (Champion, Runner-up, 3rd to 6th from the placement games, Lost in quarterfinal/semifinal, Still alive, Missed playoffs), then for each ranking below its `<ranking>_value`, `<ranking>_seed` and `<ranking>_in` (1 if that seed makes the playoffs), then `scenarios_in`, `best_seed`, `worst_seed`, `verdict` and `note`.

How it's worked out:

1. **Seeds**: final regular-season games only, ranked by record (ties count half). Teams with the same record are split by their head-to-head record against each other (the share of their games against the other tied teams that they won), then points for. That's Bottle Drop's rule; `--tiebreak points` skips head-to-head.
2. **Playoff teams**: the top 6 seeds, Bottle Drop's format (top 2 get a first-round bye). For another league pass `--playoff-teams N` or set `YAHOO_PLAYOFF_TEAMS`. With `0` it's guessed from who played in the first playoff week: the size where the top seeds that should have byes sat out and every other playoff team played another playoff team (6 if there are no playoff games yet).
3. **Bracket**: it follows the games Yahoo scheduled rather than assuming a format. Each playoff week, a game between two teams still alive is a bracket game and its loser is out; an alive team with no game had a bye. Games between eliminated playoff teams are placement games (two semifinal losers play for 3rd, two quarterfinal losers for 5th), and games between teams that missed the playoffs are consolation games. A tied playoff game sends the higher seed through.
4. **What-if seeding** ranks all 12 teams five other ways and takes the same number of playoff teams: **all-play** (`expected_wins` from the luck CSV), **best lineup** (`best_lineup_wins`), **both best lineups** (`both_best_wins`), **average schedule** (`schedule_avg_wins`) and **points for**. Ties in any of them go to points for.
5. **Verdict**: **Earned it** made the playoffs and was in under all five, **Lucky** made it but was out under three or more, **Robbed** missed but was in under three or more, **Fair** missed and was out under all five, and **Bubble** is everything in between.

Without the luck CSV only the points-for ranking is filled in. Options: `--league-id`, `--matchups-csv`, `--luck-csv`, `--playoff-teams` (default 6), `--tiebreak` (`h2h` or `points`), `--playoff-start-week` (default 15, same as `main.py`), `--bracket-out`, `--whatif-out`.

### All-time stats

Adds up every season you've pulled, by manager. It reads the season folders the web app's refresh fills (`app_data/seasons/<year>/`), never Yahoo, and the refresh runs it once at the end. In the app, pick **All time** in the season picker.

```
python alltime.py
python alltime.py --years 2024,2025,2026
```

It writes to `app_data/alltime/`:

- `managers.csv`: one row per manager. Titles, runner-ups, playoff trips and last places (with their years), career record, `win_pct`, points, playoff record, career `luck`, `wins_left_on_bench`, `worst_manager_awards` (seasons finished as worst manager) and `worst_manager_rank` (1 = most wins left on the bench over all seasons), `heartbreak_losses` (by under 5 points), the best score that still lost, `nemesis` and `favorite_victim`.
- `seasons.csv`: one row per manager per season, with the team name, record, seed, result, and how the team was matched to the manager (`yahoo_name`, `matched_by`, `check`).
- `records.csv`: the record book, top 10 in each category (highest and lowest score, blowouts, closest games, streaks, best and worst seasons and so on).
- `h2h.csv`: every manager's record against every other manager, with the playoff games also counted apart.
- `players.csv`: points each player started for each manager over the years, and how many seasons the manager rostered him. Each manager's top 15, plus everyone kept for more than one season.
- `moves.csv`: top 10 draft steals, draft busts, pickups and trades of all time, from the scores in `draft.py` and `transactions.py`.

**Who's who.** Team names change from year to year, so stats follow the manager's Yahoo name, which `main.py` saves at the end of the matchups CSV (`team1_manager`, `team2_manager`, next to `team1_key`, `team2_key`). A season pulled before those columns existed has no names: refresh it once to fill them in. Until then its teams are matched to whoever used the same team name in another season, or stand alone. If two teams share a Yahoo name in one season, the team name is added to tell them apart. You can correct any of it on the **Managers** tab (two seasons with the same name count as one person). Corrections are saved in `app_data/managers.json` and win over Yahoo.

**What counts.** Final regular-season games, and playoff games between teams still in the running for the title. Consolation and placement games count nowhere. Career records are regular season only, with the playoff record next to them; the record book, streaks, heartbreaks and head-to-head include playoffs. A tie in a playoff game goes to the team that went through. Last place is the bottom seed after the regular season. A streak carries over from one season to the next, but not over a season the manager isn't in. Playoff trips, last places and best and worst seasons wait until a season's playoff weeks have been pulled.

Options: `--seasons-dir`, `--years`, `--names-file`, `--out-dir`, and a flag per file (`--managers-out`, `--seasons-out`, `--records-out`, `--h2h-out`, `--players-out`, `--moves-out`).

### Data check

Looks for anything in the matchups and players CSVs that doesn't add up. It only reads the CSVs (no Yahoo), and the web app runs it after every refresh (the **Data check** tab).

```
python validate.py
```

By default it reads `yahoo_season_199661.csv` and `yahoo_season_199661_players.csv` (players are skipped if that file isn't there), prints what it found and writes `yahoo_data_checks.csv` with `severity` (error, warning or info), `check`, `week`, `team` and `detail`. It checks that:

- every team plays exactly once in each regular-season week, and every team has the same number of counted games
- unfinished weeks and playoff weeks are flagged and left out of records
- winners match the scores; real ties and 0-point teams in final games are flagged to double-check on Yahoo
- each team's score equals the sum of its starters' points, starters per team match the usual lineup size, and no starter in a final game is missing points
- no player appears twice in one week, every player row has a matchup (and the reverse), and no team was renamed mid-season (records are kept by team name)

Options: `--matchups-csv`, `--players-csv`, `--checks-out`, `--league-id`, `--playoff-start-week` (default 15, same as `main.py`), and `--strict` to exit with code 1 when there are errors.

### Web app

Everything above also runs as a website on your own computer, with a tab for each view: **Matchups** (weekly scores, standings, luck and schedule swap), **Recaps** (a card per team summing up its season, and its week-by-week results), **Playoffs** (the bracket, placement and consolation games, and where everyone finished), **What if** (playoff seeds under other rankings, and who got robbed), **Players** (actual vs projected for every player, points left on the bench, worst start/sit calls and points by position), **Draft grades**, **Injuries**, **Transactions** and **Data check**, plus **Settings** for your Yahoo cookie.

One-time setup:

1. `pip install -r requirements.txt` (adds FastAPI and Uvicorn).
2. Install Node.js LTS from https://nodejs.org (only needed to build the site), then open a new PowerShell window.

Start it:

```
python app.py
```

The first run builds the site (about a minute), then opens http://localhost:8000 in your browser. It only listens on this computer, not your network. Press Ctrl+C in the terminal to stop it.

Using it:

1. Open **Settings**, paste your Yahoo cookie (same steps as web mode above) and click **Save cookie**. It checks the cookie with Yahoo right away, and saves it to `yahoo_cookie.txt`, so the command-line scripts use it too.
2. Click **Refresh league data**, pick what to pull and click **Start refresh**. It runs the same commands as above (`main.py --season --source web`, `draft.py`, `transactions.py`, then `insights.py`, `playoffs.py` and `validate.py`, and `alltime.py` at the very end) and shows their output as they go. The season pull takes a few minutes. You can close the panel and keep browsing; the tabs update when it finishes.
3. If the cookie has expired, the refresh stops and the app tells you to paste a new one.

The data is saved in `app_data/seasons/<year>/` (gitignored), so the app opens instantly next time and only goes to Yahoo when you click Refresh. Each table has a **Download CSV** link. (Files left straight in `app_data/` by older versions move into the current season's folder the first time the app starts.)

#### Seasons

The **Season** picker at the top switches every tab to another season; the current season is the default, and a link with `?season=2024` opens straight on that season. To pull an old season, click **Refresh league data** and paste the league's Yahoo address for that year under **Seasons** (for example `https://football.fantasysports.yahoo.com/2025/f1/418123`, which any page of that season's league shows; each season of the league has its own league ID), or type the year and league ID, and click **Add**. Tick every season you want and click **Refresh**: they run one after another, oldest first, each with its own league ID and `--year`, and a failure in one season skips the rest of that season but carries on with the next. **Settings → Seasons** lists the same seasons, where you can also change the week a season's playoffs started (15 lately; before 2021 the NFL season was a week shorter). When the league renews for a new year, change the current season's year and league ID in Settings; the old season stays in the picker with its data. Removing a past season only takes it out of the picker; its files stay in `app_data/seasons/<year>/`.

**All time**, at the bottom of the picker, swaps the tabs for a separate set covering every season in the picker that has data: **Trophy case**, **Record book**, **Rivalries**, **Luck & shame**, **Legends & moves** and **Managers** (see [All-time stats](#all-time-stats)). A link with `?season=all` opens it.

After pulling new code, run `python app.py --rebuild` once so the site picks up the changes. Other options: `--port 8001`, `--no-browser`.

To work on the site itself: run `python app.py --api-only` in one terminal and `npm run dev` in `web/` in another, then open http://localhost:5173 (it reloads as you edit). The site is React + TypeScript (Vite) in `web/src/`, one file per tab in `web/src/tabs/`. The backend is FastAPI in `server/`.

### Publish to the web (Cloudflare Pages)

The app can put a read-only copy of these tabs online for the league, for free, on Cloudflare Pages, e.g. at `fantasy.michaelkness.com`. Pulling data still happens on your computer: click **Refresh league data**, then **Publish to web**. Publish uploads the built site plus the latest CSVs (as JSON for the pages and the raw CSVs for downloading). The published site has no Refresh button or Settings tab, and every table keeps its **Download CSV** link, with links to the raw files at the bottom of each page. Every season with data goes up (in `data/<year>/`, with the current season also in `data/` itself), so the published site has the same season picker, **All time** included (in `data/all/`; managers show under the names on the Managers tab). Your Yahoo cookie, `app_data/settings.json` and the Cloudflare token are never uploaded.

One-time setup (the same steps are on the Settings tab):

1. In the Cloudflare dashboard (the account that has michaelkness.com), copy your **account ID**: the 32-character code in the address bar after `dash.cloudflare.com/`.
2. Create an API token at **My Profile → API Tokens → Create Token → Custom token** with one permission, **Account · Cloudflare Pages · Edit**.
3. In the app's **Settings → Publish to the web**, paste both, keep the project name `chip-fantasy` (or pick another) and save.
4. Click **Publish to web → Publish now**. The first run creates the Pages project and prints its address (`https://chip-fantasy.pages.dev` or similar).
5. To use your domain: in Cloudflare, **Workers & Pages → chip-fantasy → Custom domains → Set up a domain**, enter `fantasy.michaelkness.com` and confirm. Because the domain's DNS is already on Cloudflare, it adds the DNS record for you. Enter the same domain in Settings so the app links to it.

**If uploads from your computer keep failing** (on some networks, especially under WSL, the upload connection gets cut off), switch **Settings → Publish → Upload** to **Through GitHub**. Publish then force-pushes the built site to this repo's `site` branch (it only ever holds the latest copy), and a GitHub Action on that branch uploads it to Cloudflare from GitHub's servers. One-time setup: in the repo on GitHub, **Settings → Secrets and variables → Actions**, add `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`. The push uses your normal `git push` login. If you sign in with the GitHub CLI and the push is refused for workflow files, run `gh auth refresh -s workflow`. Progress shows on the repo's **Actions** tab.

Publishing uses Cloudflare's `wrangler` tool, which `npm install` puts in `web/node_modules` (it needs Node.js 22.19 or newer). You can also publish without opening the site: `python app.py --publish`.

To limit the site to the league instead of anyone with the link, turn on Cloudflare Access (Zero Trust, free for up to 50 people): **Zero Trust → Access → Applications → Add an application → Self-hosted**, domain `fantasy.michaelkness.com`, with a policy that allows your leaguemates' emails. They then sign in with a one-time code sent to their email.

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
