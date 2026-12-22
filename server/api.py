"""FastAPI app: JSON for the React site, plus the built site itself."""

import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import datasets
from . import publish as publisher
from .config import (ALL_TIME, DEFAULT_PLAYOFF_START_WEEK, WEB_DIST, cookie_path, default_season,
                     load_settings, pin_season, save_name, save_settings, seasons)
from .refresh import JOB, STEP_ORDER, STEPS, alltime_stale, build_alltime


@asynccontextmanager
async def lifespan(_app):
    try:
        pin_season()
        datasets.migrate()  # CSVs from before seasons move into app_data/seasons/<current year>/
    except OSError as e:
        print(f"Note: couldn't move the old data files into a season folder: {e}")
    update_alltime(only_if_stale=True)
    yield


app = FastAPI(title="Chip Fantasy", lifespan=lifespan)


def update_alltime(only_if_stale=False):
    """Rebuild the all-time CSVs, unless a refresh is running (it rebuilds them at the end).
    Never raises: every other tab works without them. Returns "" or what went wrong."""
    if JOB.snapshot(since=10**9)["state"] == "running" or (only_if_stale and not alltime_stale()):
        return ""
    try:
        problem = build_alltime()
    except OSError as e:
        problem = str(e)
    if problem:
        print(f"Note: couldn't work out the all-time stats: {problem}")
    return problem


def pick_season(season, settings=None):
    """The season asked for (default: the current one), or "all" for all time. Otherwise only
    seasons set up in Settings are allowed, which also keeps the value safe to use in a file path."""
    s = settings or load_settings()
    if not season:
        return str(s["season"])
    if season == ALL_TIME:
        return season
    if season not in seasons(s):
        raise HTTPException(404, f"Season {season} isn't set up. Add it under Settings > Seasons.")
    return season


# ---------- Data ----------

@app.get("/api/status")
def status(season: str = None):
    s = load_settings()
    path = cookie_path(s)
    season = pick_season(season, s)
    return {
        "league_id": s["league_id"],
        "season": str(s["season"]),
        "seasons": [{"year": year, **info, "has_data": datasets.has_data(year)}
                    for year, info in seasons(s).items()],
        "alltime": datasets.has_data(ALL_TIME),
        "cookie": {
            "set": os.path.exists(path),
            "updated": os.path.getmtime(path) if os.path.exists(path) else None,
        },
        "datasets": datasets.summary(season),
        "steps": [{"id": k, "label": STEPS[k]} for k in STEP_ORDER],
        "refresh": JOB.snapshot(since=10**9),
        "publish": publish_info(s),
    }


def publish_info(s):
    domain = (s.get("cf_domain") or "").strip()
    return {
        "method": s.get("cf_method") or "direct",
        "account_id": s.get("cf_account_id") or "",
        "token_set": bool(s.get("cf_api_token")),
        "project": s.get("cf_project") or "",
        "domain": domain,
        "url": f"https://{domain}" if domain else (s.get("cf_url") or ""),
        "pages_url": s.get("cf_url") or "",
        "last": s.get("cf_last_publish"),
        "missing": publisher.missing_settings(s),
        "job": publisher.JOB.snapshot(since=10**9),
    }


@app.get("/api/data/{name}")
def data(name: str, season: str = None):
    season = pick_season(season)
    if name not in datasets.tables(season):
        raise HTTPException(404, f"Unknown dataset {name}")
    rows = datasets.read_rows(name, season)
    if rows is None and season == ALL_TIME:
        raise HTTPException(404, "No data yet. Refresh a season first.")
    if rows is None:
        raise HTTPException(404, f"No {season} data yet. Click Refresh league data.")
    return rows


# ---------- All time ----------

class ManagerRequest(BaseModel):
    year: str
    team: str           # the team's id that season, or its name when the id isn't known
    manager: str = ""   # blank goes back to Yahoo's name


@app.post("/api/managers")
def set_manager(req: ManagerRequest):
    """Correct who managed a team in a season, then redo the all-time stats."""
    if JOB.snapshot(since=10**9)["state"] == "running":
        raise HTTPException(409, "Wait for the refresh to finish, then change names.")
    if req.year not in seasons():
        raise HTTPException(404, f"Season {req.year} isn't set up.")
    rows = [r for r in datasets.read_rows("seasons", ALL_TIME) or [] if r["year"] == req.year]
    mine = next((r for r in rows if req.team in (r["team_id"], str(r["team_name"]))), None)
    if mine is None:
        raise HTTPException(404, f"No team {req.team} in {req.year}.")
    manager = " ".join(req.manager.split())
    if len(manager) > 60:
        raise HTTPException(400, "That name is too long.")
    if manager and any(r is not mine and str(r["manager"]).casefold() == manager.casefold() for r in rows):
        raise HTTPException(400, f"{manager} already has another team in {req.year}. Change that one first.")
    save_name(req.year, mine["team_id"] or "", str(mine["team_name"]), manager)
    problem = update_alltime()
    if problem:
        raise HTTPException(500, f"Saved, but the all-time stats couldn't be redone: {problem}")
    return datasets.read_rows("seasons", ALL_TIME)


# ---------- Refresh ----------

class RefreshRequest(BaseModel):
    steps: list[str] = STEP_ORDER
    season: str = ""   # blank means the current season
    seasons: list[str] = []   # several seasons in one go, oldest first; overrides season


@app.post("/api/refresh")
def start_refresh(req: RefreshRequest):
    if publisher.JOB.snapshot()["state"] == "running":
        raise HTTPException(409, "Wait for the publish to finish, then refresh.")
    try:
        JOB.start(req.steps, req.season or None, req.seasons or None)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    return JOB.snapshot()


@app.get("/api/refresh")
def refresh_status(since: int = 0):
    return JOB.snapshot(since=since)


@app.post("/api/refresh/cancel")
def cancel_refresh():
    JOB.cancel()
    return JOB.snapshot(since=10**9)


# ---------- Publish ----------

@app.post("/api/publish")
def start_publish():
    if JOB.snapshot()["state"] == "running":
        raise HTTPException(409, "Wait for the refresh to finish, then publish.")
    try:
        publisher.JOB.start()
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    return publisher.JOB.snapshot()


@app.get("/api/publish")
def publish_status(since: int = 0):
    return publisher.JOB.snapshot(since=since)


class CloudflareRequest(BaseModel):
    account_id: str
    project: str
    domain: str = ""
    api_token: str = ""   # blank keeps the saved one
    method: str = "direct"


@app.post("/api/settings/cloudflare")
def update_cloudflare(req: CloudflareRequest):
    account = req.account_id.strip()
    project = req.project.strip().lower()
    domain = req.domain.strip().lower().removeprefix("https://").removeprefix("http://").strip("/")
    if account and not (len(account) == 32 and all(c in "0123456789abcdef" for c in account.lower())):
        raise HTTPException(400, "The account ID is the 32-character code on your Cloudflare dashboard's "
                                 "Workers & Pages page (or in its URL).")
    if not publisher.PROJECT_NAME.match(project):
        raise HTTPException(400, "Use lowercase letters, numbers and dashes for the project name, like chip-fantasy.")
    if domain and ("/" in domain or "." not in domain or " " in domain):
        raise HTTPException(400, "Enter just the domain, like fantasy.michaelkness.com.")
    if req.method not in ("direct", "github"):
        raise HTTPException(400, "Pick how to upload: direct or github.")
    updates = {"cf_account_id": account, "cf_project": project, "cf_domain": domain, "cf_method": req.method}
    if req.api_token.strip():
        updates["cf_api_token"] = req.api_token.strip()
    if project != load_settings().get("cf_project"):
        updates["cf_url"] = ""  # a different project has a different pages.dev address
    save_settings(updates)
    return status()


# ---------- Settings ----------

class CookieRequest(BaseModel):
    cookie: str


class SettingsRequest(BaseModel):
    league_id: str
    season: str = ""                  # blank keeps the current season's year
    playoff_start_week: int = 0       # 0 keeps the saved one


class SeasonRequest(BaseModel):
    year: str
    league_id: str
    playoff_start_week: int = DEFAULT_PLAYOFF_START_WEEK


def _league_id(raw):
    lid = raw.strip()
    if not lid.isdigit():
        raise HTTPException(400, "The league ID is the number in the league's URL, like 199661.")
    return lid


def _year(raw):
    year = raw.strip()
    if not (year.isdigit() and 2000 <= int(year) <= int(default_season()) + 1):
        raise HTTPException(400, "Enter the season's year, like 2025.")
    return year


def _playoff_week(week):
    if not 10 <= week <= 18:
        raise HTTPException(400, "The playoffs start in a week between 10 and 18 (15 for this league lately).")
    return week


@app.post("/api/settings")
def update_settings(req: SettingsRequest):
    """The current season: its year and league ID. Moving to a new year keeps the old season
    in the season picker (as a past season with its own league ID)."""
    s = load_settings()
    updates = {"league_id": _league_id(req.league_id)}
    if req.playoff_start_week:
        updates["playoff_start_week"] = _playoff_week(req.playoff_start_week)
    year = _year(req.season) if req.season.strip() else str(s["season"])
    if year != str(s["season"]):
        past = dict(s.get("past_seasons") or {})
        old = str(s["season"])
        past.setdefault(old, {"league_id": str(s["league_id"]),
                              "playoff_start_week": int(s.get("playoff_start_week") or DEFAULT_PLAYOFF_START_WEEK)})
        past.pop(year, None)
        updates.update({"season": year, "past_seasons": past})
    save_settings(updates)
    update_alltime()
    return status()


@app.post("/api/settings/seasons")
def save_season(req: SeasonRequest):
    """Add or change a past season, so it can be refreshed and picked in the header."""
    s = load_settings()
    year = _year(req.year)
    if year == str(s["season"]):
        raise HTTPException(400, f"{year} is the current season; change its league ID under League above.")
    past = dict(s.get("past_seasons") or {})
    past[year] = {"league_id": _league_id(req.league_id),
                  "playoff_start_week": _playoff_week(req.playoff_start_week)}
    save_settings({"past_seasons": past})
    update_alltime()  # its files may still be here from before
    return status()


@app.delete("/api/settings/seasons/{year}")
def remove_season(year: str):
    """Take a past season out of the picker. Its CSVs stay in app_data/seasons/<year>/."""
    s = load_settings()
    past = dict(s.get("past_seasons") or {})
    if past.pop(year, None) is None:
        raise HTTPException(404, f"No past season {year}.")
    save_settings({"past_seasons": past})
    update_alltime()
    return status()


@app.post("/api/cookie")
def set_cookie(req: CookieRequest):
    from yahoo_web import WebLoginError, load_cookie
    raw = req.cookie.strip()
    path = cookie_path()
    tmp = path + ".new"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(raw + "\n")
    try:
        load_cookie(tmp)  # same checks the scripts do
    except WebLoginError:
        os.remove(tmp)
        raise HTTPException(400, "That doesn't look like a Cookie header. It should be a long "
                                 "line of name=value pairs separated by semicolons.")
    os.replace(tmp, path)
    return status()


@app.post("/api/cookie/test")
def test_cookie():
    from yahoo_web import WebLoginError, YahooWeb
    s = load_settings()
    try:
        yw = YahooWeb(s["league_id"], cookie_path(s), delay=0, retries=1)
        yw.get_html("")
    except WebLoginError as e:
        return {"ok": False, "message": str(e)}
    except Exception as e:  # network trouble, Yahoo down, ...
        return {"ok": False, "message": f"Couldn't reach Yahoo: {e}"}
    return {"ok": True, "message": "Yahoo accepted the cookie.", "checked": time.time()}


# ---------- The React site ----------

if os.path.isdir(WEB_DIST):
    app.mount("/assets", StaticFiles(directory=os.path.join(WEB_DIST, "assets")), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def site(path: str):
        f = os.path.join(WEB_DIST, path)
        if path and os.path.isfile(f) and os.path.commonpath([WEB_DIST, os.path.abspath(f)]) == WEB_DIST:
            return FileResponse(f)
        return FileResponse(os.path.join(WEB_DIST, "index.html"))
