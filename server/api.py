"""FastAPI app: JSON for the React site, plus the built site itself."""

import os
import time
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import datasets, gdrive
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


# ---------- Google Drive export ----------

def _drive_call(fn, *args):
    try:
        return fn(*args)
    except gdrive.NotSignedIn as e:
        raise HTTPException(401, str(e))
    except gdrive.FolderNotAccessible as e:
        raise HTTPException(409, str(e))
    except gdrive.DriveError as e:
        raise HTTPException(400, str(e))


class DriveClientRequest(BaseModel):
    client_json: str = ""
    api_key: str | None = None


class DriveSettingsRequest(BaseModel):
    folder: str | None = None
    folder_name: str | None = None
    format: str | None = None


class DriveExportRequest(BaseModel):
    datasets: list[str]
    format: str


@app.get("/api/drive")
def drive_status():
    return gdrive.status()


@app.post("/api/drive/client")
def drive_client(req: DriveClientRequest):
    _drive_call(gdrive.save_client, req.client_json, req.api_key)
    return gdrive.status()


@app.post("/api/drive/settings")
def drive_settings(req: DriveSettingsRequest):
    updates = {}
    if req.folder is not None:
        fid = _drive_call(gdrive.folder_id_from, req.folder)
        updates["drive_folder_id"] = fid
        updates["drive_folder_name"] = (req.folder_name or "").strip()
    if req.format is not None:
        if req.format not in gdrive.FORMATS:
            raise HTTPException(400, "Format is csv or sheets.")
        updates["drive_format"] = req.format
    save_settings(updates)
    return gdrive.status()


@app.get("/api/drive/login", include_in_schema=False)
def drive_login(request: Request):
    # Google sends you back to this same server; desktop-app clients accept any localhost port.
    redirect = str(request.url_for("drive_callback"))
    try:
        return RedirectResponse(gdrive.login_url(redirect))
    except gdrive.DriveError as e:
        return RedirectResponse("/?drive_error=" + quote(str(e)) + "#settings")


@app.get("/api/drive/callback", include_in_schema=False)
def drive_callback(state: str = "", code: str = "", error: str = ""):
    if error:
        msg = "Sign-in was cancelled." if error == "access_denied" else f"Google said: {error}"
        return RedirectResponse("/?drive_error=" + quote(msg) + "#settings")
    try:
        gdrive.finish_login(code, state)
    except gdrive.DriveError as e:
        return RedirectResponse("/?drive_error=" + quote(str(e)) + "#settings")
    return RedirectResponse("/?drive=connected#settings")


@app.post("/api/drive/logout")
def drive_logout():
    gdrive.logout()
    return gdrive.status()


@app.get("/api/drive/folder")
def drive_folder():
    f = _drive_call(gdrive.get_folder, load_settings()["drive_folder_id"])
    if f.get("name") and f["name"] != load_settings().get("drive_folder_name"):
        save_settings({"drive_folder_name": f["name"]})
    return {"id": f["id"], "name": f.get("name"), "link": f.get("webViewLink")}


@app.post("/api/drive/folder/create")
def drive_create_folder():
    f = _drive_call(gdrive.create_folder)
    save_settings({"drive_folder_id": f["id"], "drive_folder_name": f.get("name", "")})
    return gdrive.status()


@app.get("/api/drive/picker")
def drive_picker():
    return _drive_call(gdrive.picker_config)


@app.post("/api/drive/export")
def drive_export(req: DriveExportRequest):
    out = _drive_call(gdrive.export, req.datasets, req.format)
    save_settings({"drive_format": req.format})
    return out


# ---------- The React site ----------

if os.path.isdir(WEB_DIST):
    app.mount("/assets", StaticFiles(directory=os.path.join(WEB_DIST, "assets")), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def site(path: str):
        f = os.path.join(WEB_DIST, path)
        if path and os.path.isfile(f) and os.path.commonpath([WEB_DIST, os.path.abspath(f)]) == WEB_DIST:
            return FileResponse(f)
        return FileResponse(os.path.join(WEB_DIST, "index.html"))
