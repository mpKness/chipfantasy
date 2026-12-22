# AGENTS.md

Guidance for coding agents (Claude Code, Codex, Cursor and others) working in this repo. People should start with [CONTRIBUTING.md](CONTRIBUTING.md); the [README](README.md) documents every command, CSV column and scoring method.

## What this is

Python scripts that pull stats for one Yahoo Fantasy Football league ("Bottle Drop", 12 teams, keeper league, 2026 league ID `199661`, game key `470`) and write CSVs, plus a local web app over those CSVs that can publish a read-only copy to Cloudflare Pages (fantasy.michaelkness.com). A few league members run it on their own machines (Windows PowerShell, WSL, macOS).

The Yahoo Fantasy API returns 403 until Yahoo approves the app, so all real data comes from **web mode**: scraping the league's website pages with the user's browser cookie in `yahoo_cookie.txt`. Keep API-mode code working but don't rely on it.

## Layout

| Path | What it does |
| --- | --- |
| `main.py` | Weekly matchups + players CSVs (`--week`, `--weeks`, `--season`; `--source web`). Also writes the injuries CSV on multi-week runs. |
| `yahoo_web.py` | Fetches and parses Yahoo league pages with the cookie (scoreboard, matchup pages, team keys). |
| `injuries.py`, `nfl_status.py` | Points lost to injury. Historical injury status comes from nflverse files downloaded into `nfl_data/`, not Yahoo tags (Yahoo only shows today's tag). |
| `draft.py` | Draft grades from the Draft Results page and season points. |
| `records.py` | Shared rules for matchup status (final / in progress / not started), winners and playoff weeks. Only final, regular-season games count toward records. |
| `validate.py` | Data check over the matchups and players CSVs (no Yahoo); runs after every refresh. |
| `transactions.py` | Value of pickups, drops and trades, using the weekly rosters in the players CSV. |
| `insights.py` | Luck (all-play, schedule swap), lineup efficiency (best possible lineup, worst calls, points by position), points by source, trades and the per-team season recap (Recaps tab), from the season, draft, transactions and injuries CSVs. No Yahoo calls; the refresh runs it last, automatically. |
| `playoffs.py` | Playoff bracket (follows the playoff-week games from the seeds) and what-if seeding under all-play, best-lineup, schedule and points rankings, from the matchups and luck CSVs. No Yahoo calls; the refresh runs it after `insights.py`. |
| `alltime.py` | All-time stats by manager over every season folder: trophies, record book, head-to-head, career luck, legends, best moves. Matches teams to managers across seasons (Yahoo nickname, then `app_data/managers.json` corrections). No Yahoo calls; the refresh runs it once at the end. |
| `app.py` | Starts the web app (FastAPI on 127.0.0.1:8000), building `web/` first if needed. `--rebuild`, `--api-only`, `--publish`. |
| `server/` | FastAPI backend. `refresh.py` runs the scripts above as subprocesses into `app_data/seasons/<year>/` (one folder per season, each with its own league ID from Settings); `datasets.py` maps dataset names to CSVs; `publish.py` builds and uploads the viewer; `config.py` paths and settings. |
| `web/` | React + TypeScript + Vite. One file per tab in `web/src/tabs/`; the tabs shown for the season picker's "All time" are in `web/src/tabs/alltime/`. `npm run build:viewer` builds the read-only published copy (`VIEWER` in `api.ts`), which reads `data/*.json` instead of the API. |
| `tests/` | `unittest` tests; parsers run against saved HTML in `tests/fixtures/`. |

Data flow: scripts → CSVs → `server/datasets.py` → `/api/data/<name>?season=<year>` → tab via `useDataset("<name>")`, which follows the header's season picker. Publish turns each season's datasets into `data/<year>/<name>.json` + the raw CSV (the current season also in `data/`). "All time" is the pseudo-season `all`: files in `app_data/alltime/`, names in `ALLTIME_DATASETS`, published to `data/all/`.

## Commands

```
pip install -r requirements.txt          # in a venv (.venv/ is gitignored)
python -m unittest discover tests        # all tests, offline, under a second
python app.py --rebuild                  # rebuild the site and start the app
python app.py --api-only                 # backend only; then `npm run dev` in web/ (port 5173)
cd web && npm install && npm run build   # type-check + build the site
```

Running `main.py`, `draft.py`, `transactions.py` or a refresh hits Yahoo with the user's cookie. Don't run them unless the user asks; prefer tests with fixtures. If there's no `yahoo_cookie.txt`, you can't fetch real pages, so say so rather than guessing at page structure.

## Rules

- **Never read out, print, log, commit or send anywhere** `yahoo_cookie.txt`, `env.sh`, `yahoo_token.json` or `app_data/settings.json` (holds a Cloudflare token). The cookie is a live Yahoo login.
- Never commit generated data: `yahoo_*.csv`, `app_data/`, `web_pages/`, `nfl_data/`, `web/dist*`. They're gitignored; don't force-add them.
- Tests must not touch the network. For a new parser, add a trimmed real page to `tests/fixtures/` and test against it. Saved pages come from `--save-html`; scrub anything personal before committing one.
- Keep scraping and scoring logic in the root scripts. The web backend only runs them as subprocesses and reads their CSVs; don't duplicate logic in `server/` or `web/`.
- Each script is a standalone CLI: `argparse`, `--league-id`, `--cookie-file`, an output-path flag per CSV it writes, sensible defaults so a bare `python script.py` works. The refresh step passes explicit paths into `app_data/`.
- New CSV columns go at the end of the row unless there's a reason not to, so existing downloads and spreadsheets keep lining up. Labels that look numeric (ids, dates) go in `TEXT_COLUMNS` in `server/datasets.py`.
- Be polite to Yahoo: keep the existing `--delay` between page loads and the retry/backoff behaviour.
- Must run on Windows: use `os.path`/`pathlib`, open files with `encoding="utf-8"` and CSVs with `newline=""`, no shell-only commands in Python.
- The published viewer is read-only and public. Nothing secret, and no refresh or settings UI, may end up in the `viewer` build.
- When you add or change a command, CSV column or scoring rule, update the README in the same change. Update CONTRIBUTING.md if setup steps change.

## Adding a stat

New column: add it where the CSV rows are built (`main.py`/`yahoo_web.py`, `injuries.py`, `draft.py`, `transactions.py`, `insights.py`), then a `col(...)` in the matching `web/src/tabs/*.tsx`.

New view: script in the repo root → test with fixture → step in `server/refresh.py` (`STEPS`, `STEP_ORDER`, `step_command`) → entry in `DATASETS` in `server/datasets.py` → tab in `web/src/tabs/` registered in `ALL_TABS` and the render list in `web/src/App.tsx` → README section. `web/src/tabs/Injuries.tsx` is the simplest tab to copy.

## Before you finish

1. `python -m unittest discover tests` passes.
2. If `web/` changed: `npm run build` in `web/` passes (it type-checks).
3. `git status` shows no secrets or generated data.
4. Work on a branch and open a pull request against `main`; describe what changed and how it was checked.
