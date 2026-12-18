# Working on Chip Fantasy

This is the guide for anyone besides Michael who wants to run the project on their own computer, pull the latest week's data, or add a new stat. The [README](README.md) is the full reference for every command and how each number is calculated. This page is the "how do I get going" version.

- [What you need](#what-you-need)
- [One-time setup](#one-time-setup)
- [Pull the latest week](#pull-the-latest-week)
- [Publish to the league site](#publish-to-the-league-site)
- [Making changes](#making-changes)
- [Adding your own stat](#adding-your-own-stat)
- [Troubleshooting](#troubleshooting)

## What you need

- **A Yahoo account that's in the Bottle Drop league.** The scripts read the league's pages on the Yahoo website as you, using your browser's login cookie. Everyone uses their own cookie. Never share yours or ask for someone else's.
- **Python 3.11 or newer** (Michael uses 3.14). https://www.python.org/downloads/
- **Node.js LTS, 22.19 or newer.** Only used to build the website. https://nodejs.org
- **Git**, plus a GitHub account if you want to push changes. The repo is public, so anyone can clone it. To push branches here, ask Michael to add you under the repo's **Settings → Collaborators**.

The Yahoo Fantasy API (`env.sh`, `yahoo_token.json`) is blocked until Yahoo approves the app, so you don't need a Yahoo developer app. Everything runs in **web mode** (`--source web`) with the cookie.

## One-time setup

### 1. Get the code

```
git clone https://github.com/mpKness/chipfantasy.git
cd chipfantasy
```

### 2. Make a Python virtual environment and install the packages

Windows (PowerShell):

```
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell refuses to run `Activate.ps1`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then try again.

macOS, Linux or WSL:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Activate the venv again (the second line) every time you open a new terminal. `.venv/` is gitignored.

### 3. Check that it works

```
python -m unittest discover tests
```

This runs the parsers against saved pages in `tests/fixtures/`, so it doesn't touch Yahoo. All tests should pass.

### 4. Start the app and add your cookie

```
python app.py
```

The first run builds the website (about a minute) and opens http://localhost:8000. Then:

1. In Chrome or Edge, open https://football.fantasysports.yahoo.com/f1/199661 while signed in to Yahoo.
2. Press F12, click the **Network** tab, then press F5.
3. Click the first row (named `199661`). Under **Headers → Request Headers**, find `Cookie:`, right-click its value and copy it. It's long and starts with something like `A1=` or `B=`.
4. In the app, open **Settings**, paste it and click **Save cookie**. It checks the cookie with Yahoo right away.

The cookie is saved to `yahoo_cookie.txt` in the repo folder. It's gitignored, and it is effectively your Yahoo login, so don't commit it, paste it anywhere else or send it to anyone. It expires every so often; when a refresh says so, repeat these steps.

## Pull the latest week

Once a week's games are final (Tuesday morning is safe):

1. Activate the venv and run `python app.py`.
2. Click **Refresh league data**, leave all three boxes ticked and click **Start refresh**. It reads every week of the season so far (a few minutes), then draft grades and transactions.
3. Check the tabs. The data lives in `app_data/` on your computer only.

The same thing from the command line, if you'd rather have the CSVs in the repo folder:

```
python main.py --season --source web    # matchups, players, injuries
python draft.py                         # draft grades
python transactions.py                  # pickups, drops and trades
```

Just one week: `python main.py --week 14 --source web`.

None of this data is committed to git. Every CSV the scripts write (`yahoo_*.csv`) and `app_data/` are gitignored, so each person pulls their own copy.

## Publish to the league site

**Publish to web** replaces the public read-only site (fantasy.michaelkness.com) with whatever is in *your* `app_data/`. So refresh all three steps first, or you'll publish stale or missing tabs.

How you publish depends on Michael's setup:

- **Through GitHub (recommended for everyone but Michael).** In **Settings → Publish to the web**, set Upload to **Through GitHub** and keep the project name `chip-fantasy`. Publish pushes the built site to this repo's `site` branch, and a GitHub Action uploads it to Cloudflare using secrets already stored in the repo. You need push access to the repo (collaborator) and a working `git push` login. Nobody needs the Cloudflare token.
- **Direct.** Uploads from your computer with a Cloudflare API token. Only Michael has that token; don't ask for it to be shared, use Through GitHub instead.

Only one person needs to publish each week. Agree who, so two people don't publish over each other with different data.

## Making changes

1. Get the latest code and make a branch:

   ```
   git checkout main
   git pull
   git checkout -b yourname/short-description
   ```

2. Make your change. If you touched anything under `web/`, run `python app.py --rebuild` to see it.
3. Run the tests: `python -m unittest discover tests`. If you changed the website, also run `npm run build` in `web/` to catch TypeScript errors.
4. Commit and push your branch, then open a pull request on GitHub against `main`. Say what changed and how you checked it (a screenshot of the tab helps).

After pulling someone else's changes: `pip install -r requirements.txt` if `requirements.txt` changed, and `python app.py --rebuild` so the site picks up their changes.

Before you commit, run `git status` and make sure none of these are in it: `yahoo_cookie.txt`, `env.sh`, `yahoo_token.json`, `app_data/`, any `yahoo_*.csv`. They're all gitignored, so they shouldn't show up unless something's been forced.

Using Claude Code, Codex, Cursor or another coding agent? It will read [AGENTS.md](AGENTS.md) (Claude Code reads [CLAUDE.md](CLAUDE.md), which points to the same file). It has the project layout and rules.

## Adding your own stat

Most stats fit one of two shapes.

**A new column on an existing CSV** (say, a player's points rank that week). Add it where that CSV's rows are built: players and matchups rows in `main.py` (web-mode page parsing is in `yahoo_web.py`), injury columns in `injuries.py`, draft in `draft.py`, transactions in `transactions.py`. Then show it in the matching tab in `web/src/tabs/` by adding a `col("your_column", "Label")` to its table. If the column is a label that only looks numeric (an id, a date), add it to `TEXT_COLUMNS` in `server/datasets.py`.

**A whole new view** (a new script and tab):

1. **Script.** Write `yourstat.py` in the repo root, following `draft.py` or `transactions.py`: an `argparse` CLI with `--league-id`, `--cookie-file` and an `--…-out` flag for each CSV it writes, reusing `yahoo_web.py` to fetch pages with the cookie. If it can work from the players CSV (`--players-csv`) instead of hitting Yahoo again, even better.
2. **Test.** Save a real page with `--save-html`, copy the one you need into `tests/fixtures/`, and add `tests/test_yourstat.py` that parses it and checks the numbers. Tests must not call Yahoo.
3. **Refresh step.** In `server/refresh.py`, add the step to `STEPS` and `STEP_ORDER` and its command to `step_command`, writing into `data_path("yourstat.csv")`.
4. **Dataset.** In `server/datasets.py`, add `"yourstat": ("yourstat.csv", "yourstep")` to `DATASETS`. That alone makes it available at `/api/data/yourstat` and includes it in Publish.
5. **Tab.** Copy `web/src/tabs/Injuries.tsx` (the simplest tab) to `web/src/tabs/YourStat.tsx`, change `useDataset("injuries")` and the columns, then register it in `web/src/App.tsx`: import it, add `{ id: "yourstat", label: "Your stat", step: "yourstep" }` to `ALL_TABS`, and add a `{tab === "yourstat" && <YourStat />}` line.
6. **Docs.** Add a section to the README: the command, the columns, and how the number is worked out.

To work on the website with live reload: run `python app.py --api-only` in one terminal and `npm run dev` in `web/` in another, then open http://localhost:5173.

## Troubleshooting

- **"cookie is missing or expired"**: paste a fresh cookie in Settings (steps above). Make sure you copied it from a page in the 199661 league while signed in.
- **The site looks old after pulling**: `python app.py --rebuild`.
- **`npm` not found**: install Node.js LTS and open a new terminal.
- **A page stops parsing** (Yahoo changed its layout): rerun the command with `--save-html` and look at the saved pages in `web_pages/`, or send them to whoever is fixing the parser. They contain your team pages but not your cookie.
- **Port 8000 already in use**: `python app.py --port 8001`.
- **Publish Through GitHub is refused**: check that you can `git push` to the repo. If you sign in with the GitHub CLI and it complains about workflow files, run `gh auth refresh -s workflow`.
