"""FastAPI app: JSON for the React site, plus the built site itself."""

import os
import time

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import datasets
from . import publish as publisher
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
    if publisher.JOB.snapshot()["state"] == "running":
        raise HTTPException(409, "Wait for the publish to finish, then refresh.")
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
