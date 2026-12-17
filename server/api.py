"""FastAPI app: JSON for the React site, plus the built site itself."""

import os
import time

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import datasets
from .config import WEB_DIST, cookie_path, load_settings, save_settings
from .refresh import JOB, STEP_ORDER, STEPS

app = FastAPI(title="Chip Fantasy")


# ---------- Data ----------

@app.get("/api/status")
def status():
    s = load_settings()
    path = cookie_path(s)
    return {
        "league_id": s["league_id"],
        "cookie": {
            "set": os.path.exists(path),
            "updated": os.path.getmtime(path) if os.path.exists(path) else None,
        },
        "datasets": datasets.summary(),
        "steps": [{"id": k, "label": STEPS[k]} for k in STEP_ORDER],
        "refresh": JOB.snapshot(since=10**9),
    }


@app.get("/api/data/{name}")
def data(name: str):
    if name not in datasets.DATASETS:
        raise HTTPException(404, f"Unknown dataset {name}")
    rows = datasets.read_rows(name)
    if rows is None:
        raise HTTPException(404, "No data yet. Click Refresh league data.")
    return rows


# ---------- Refresh ----------

class RefreshRequest(BaseModel):
    steps: list[str] = STEP_ORDER


@app.post("/api/refresh")
def start_refresh(req: RefreshRequest):
    try:
        JOB.start(req.steps)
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


# ---------- Settings ----------

class CookieRequest(BaseModel):
    cookie: str


class SettingsRequest(BaseModel):
    league_id: str


@app.post("/api/settings")
def update_settings(req: SettingsRequest):
    lid = req.league_id.strip()
    if not lid.isdigit():
        raise HTTPException(400, "The league ID is the number in the league's URL, like 199661.")
    save_settings({"league_id": lid})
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
