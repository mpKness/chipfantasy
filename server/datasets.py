"""The CSVs the refresh writes into app_data/, read back as JSON rows."""

import csv
import os

from .config import ALL_TIME, data_path, load_settings, move_legacy_files

# name -> (file, which refresh step writes it)
DATASETS = {
    "matchups": ("matchups.csv", "season"),
    "players": ("players.csv", "season"),
    "injuries": ("injuries.csv", "season"),
    "draft_picks": ("draft_picks.csv", "draft"),
    "draft_grades": ("draft_grades.csv", "draft"),
    "transactions": ("transactions.csv", "transactions"),
    "transaction_teams": ("transaction_teams.csv", "transactions"),
    "luck": ("luck.csv", "insights"),
    "lineups": ("lineups.csv", "insights"),
    "schedules": ("schedules.csv", "insights"),
    "positions": ("positions.csv", "insights"),
    "sources": ("sources.csv", "insights"),
    "trades": ("trades.csv", "insights"),
    "recap": ("recap.csv", "insights"),
    "bracket": ("bracket.csv", "playoffs"),
    "whatif": ("whatif.csv", "playoffs"),
    "data_checks": ("data_checks.csv", "checks"),
}

# The same for "All time" (season "all"), written by alltime.py from every season's CSVs.
ALLTIME_DATASETS = {name: (f"{name}.csv", "alltime")
                    for name in ("managers", "seasons", "records", "h2h", "players", "moves")}


def tables(season=None):
    return ALLTIME_DATASETS if season == ALL_TIME else DATASETS


# Columns that look numeric but are labels, so they stay strings.
TEXT_COLUMNS = {"player_key", "team_key", "player_id", "txn_id", "team_id", "date",
                "game_status", "status_now", "injury_status", "absence_reason",
                "team1_key", "team2_key", "team1_manager", "team2_manager", "manager", "yahoo_name",
                "opponent", "nemesis", "favorite_victim", "year", "years", "title_years", "last_place_years"}


def _value(col, raw):
    if raw is None or raw == "":
        return None
    if col in TEXT_COLUMNS:
        return raw
    try:
        n = float(raw)
    except ValueError:
        return raw
    return int(n) if n.is_integer() and "." not in raw else n


def migrate(settings=None):
    """Move CSVs left in app_data/ by versions before seasons into the current season's folder."""
    return move_legacy_files([fname for fname, _step in DATASETS.values()], settings)


def read_rows(name, season=None):
    path = data_path(tables(season)[name][0], season)
    if not os.path.exists(path):
        return None
    with open(path, newline="", encoding="utf-8") as f:
        return [{k: _value(k, v) for k, v in row.items()} for row in csv.DictReader(f)]


def summary(season=None):
    season = season or load_settings()["season"]
    out = {}
    for name, (fname, step) in tables(season).items():
        path = data_path(fname, season)
        out[name] = {
            "step": step,
            "exists": os.path.exists(path),
            "updated": os.path.getmtime(path) if os.path.exists(path) else None,
        }
    return out


def has_data(season):
    return any(os.path.exists(data_path(fname, season)) for fname, _step in tables(season).values())
