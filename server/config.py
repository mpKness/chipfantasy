"""Paths and settings shared by the web app's backend."""

import json
import os
import shutil
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "app_data")
WEB_DIST = os.path.join(ROOT, "web", "dist")
VIEWER_DIST = os.path.join(ROOT, "web", "dist-viewer")
PUBLISH_DIR = os.path.join(DATA_DIR, "publish")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")


def default_season(today: date = None) -> str:
    """The fantasy season in progress: from August on it's this year's, before that last year's."""
    today = today or date.today()
    return str(today.year if today.month >= 8 else today.year - 1)


DEFAULT_PLAYOFF_START_WEEK = 15

DEFAULTS = {
    "league_id": os.getenv("YAHOO_LEAGUE_ID", "199661"),
    # The season league_id belongs to: the default in the season picker. Each season of a keeper
    # league has its own league ID, so older seasons are listed in past_seasons.
    "season": os.getenv("YAHOO_SEASON", "") or default_season(),
    "playoff_start_week": DEFAULT_PLAYOFF_START_WEEK,
    # {"2025": {"league_id": "123456", "playoff_start_week": 15}, ...}
    "past_seasons": {},
    "cookie_file": os.getenv("YAHOO_COOKIE_FILE", "yahoo_cookie.txt"),
    # Cloudflare Pages, for Publish. The token stays in app_data/settings.json (gitignored)
    # and is never sent back to the page or published.
    "cf_account_id": os.getenv("CLOUDFLARE_ACCOUNT_ID", ""),
    "cf_api_token": os.getenv("CLOUDFLARE_API_TOKEN", ""),
    "cf_project": os.getenv("CLOUDFLARE_PAGES_PROJECT", "chip-fantasy"),
    # How Publish uploads: "direct" (wrangler from this computer) or "github" (push the site to
    # the repo's `site` branch; a GitHub Action uploads it to Cloudflare from GitHub's servers).
    "cf_method": "direct",
    "cf_last_publish": None,
    "cf_url": "",       # the pages.dev address, filled in after the first publish
    "cf_domain": "",    # optional custom domain, e.g. fantasy.michaelkness.com
}


def load_settings() -> dict:
    s = dict(DEFAULTS)
    if os.path.exists(SETTINGS_FILE):
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            s.update({k: v for k, v in json.load(f).items() if v})
    return s


def save_settings(updates: dict) -> dict:
    os.makedirs(DATA_DIR, exist_ok=True)
    s = load_settings()
    s.update(updates)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump({k: s[k] for k in DEFAULTS}, f, indent=2)
    return s


def cookie_path(settings: dict = None) -> str:
    path = (settings or load_settings())["cookie_file"]
    return path if os.path.isabs(path) else os.path.join(ROOT, path)


def seasons(settings: dict = None) -> dict:
    """Every season the app knows, newest first: {"2026": {"league_id", "playoff_start_week",
    "current"}}. The current one comes from league_id/season, the rest from past_seasons."""
    s = {**DEFAULTS, **settings} if settings else load_settings()
    current = str(s["season"])
    out = {current: {"league_id": str(s["league_id"]),
                     "playoff_start_week": int(s.get("playoff_start_week") or DEFAULT_PLAYOFF_START_WEEK),
                     "current": True}}
    for year, info in (s.get("past_seasons") or {}).items():
        if str(year) != current and info.get("league_id"):
            out[str(year)] = {"league_id": str(info["league_id"]),
                              "playoff_start_week": int(info.get("playoff_start_week")
                                                        or DEFAULT_PLAYOFF_START_WEEK),
                              "current": False}
    return dict(sorted(out.items(), key=lambda kv: kv[0], reverse=True))


# "All time" in the season picker: its CSVs (alltime.py) sit in app_data/alltime/.
ALL_TIME = "all"


def season_dir(season) -> str:
    if season == ALL_TIME:
        return os.path.join(DATA_DIR, "alltime")
    return os.path.join(DATA_DIR, "seasons", str(season))


def data_path(name: str, season=None) -> str:
    """Where a season's CSV lives: app_data/seasons/<year>/<name>. No season means the current one."""
    return os.path.join(season_dir(season or load_settings()["season"]), name)


def names_path() -> str:
    """Corrections to who managed which team: {"2025": {"<team id or name>": "Mike"}}."""
    return os.path.join(DATA_DIR, "managers.json")


def load_names() -> dict:
    if not os.path.exists(names_path()):
        return {}
    with open(names_path(), encoding="utf-8") as f:
        return json.load(f)


def save_name(year: str, team_id: str, team_name: str, manager: str):
    """Say who managed a team that season; a blank manager goes back to Yahoo's name. Saved by
    team id when it's known, since the name can still change during the season."""
    names = load_names()
    fixes = names.setdefault(str(year), {})
    fixes.pop(team_id, None)
    fixes.pop(team_name, None)
    if manager:
        fixes[team_id or team_name] = manager
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(names_path(), "w", encoding="utf-8") as f:
        json.dump({y: teams for y, teams in names.items() if teams}, f, indent=2, ensure_ascii=False)


def pin_season():
    """Save the current season's year next to its league ID the first time, so the app doesn't
    quietly treat this league ID as next year's when August comes around."""
    saved = {}
    if os.path.exists(SETTINGS_FILE):
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            saved = json.load(f)
    if not saved.get("season"):
        save_settings({"season": load_settings()["season"]})


def move_legacy_files(names, settings: dict = None):
    """Before seasons, the CSVs sat straight in app_data/. Move them into the current season's
    folder (only when that folder doesn't have the file yet, so nothing is overwritten)."""
    if not os.path.isdir(DATA_DIR):
        return []
    season = str((settings or load_settings())["season"])
    moved = []
    for name in names:
        old, new = os.path.join(DATA_DIR, name), data_path(name, season)
        if os.path.isfile(old) and not os.path.exists(new):
            os.makedirs(os.path.dirname(new), exist_ok=True)
            shutil.move(old, new)
            moved.append(name)
    return moved
