"""Export the app's CSVs to a Google Drive folder.

Sign-in is Google's OAuth flow for desktop apps with the drive.file scope: the app
can only see and change files it created (or a folder you picked for it in the
Google folder picker), never the rest of your Drive.

Files kept in app_data/ (gitignored):
  google_client.json  the OAuth client ID/secret (and optional API key) from Google Cloud
  google_token.json   your sign-in (refresh token), deleted when you disconnect
"""

import base64
import hashlib
import json
import os
import re
import secrets
import time
import urllib.parse

import requests

from . import datasets
from .config import data_path, load_settings

SCOPES = ["https://www.googleapis.com/auth/drive.file", "openid", "email"]
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3"
FOLDER_MIME = "application/vnd.google-apps.folder"
SHEET_MIME = "application/vnd.google-apps.spreadsheet"
FORMATS = ("csv", "sheets")
NEW_FOLDER_NAME = "Chip Fantasy exports"

# Friendly names for the export checklist, in the order it shows them.
LABELS = {
    "matchups": "Weekly matchups",
    "players": "Players (actual vs projected)",
    "injuries": "Injury losses",
    "draft_picks": "Draft picks",
    "draft_grades": "Draft grades",
    "transactions": "Transactions (each move)",
    "transaction_teams": "Transactions by team",
}

http = requests.Session()  # replaced in tests


class DriveError(Exception):
    """Something the person can fix; the message is shown in the app."""


class NotSignedIn(DriveError):
    pass


class FolderNotAccessible(DriveError):
    pass


def client_file():
    return data_path("google_client.json")


def token_file():
    return data_path("google_token.json")


def _read(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".new"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


# ---------- Client setup ----------

def parse_client(raw: str) -> dict:
    """Accept the JSON file Google Cloud downloads for an OAuth client, as pasted text."""
    try:
        j = json.loads(raw)
    except ValueError:
        raise DriveError("That isn't the JSON file from Google Cloud. Paste the whole file, starting with {.")
    inner = j.get("installed") or j.get("web") or j
    cid, secret = inner.get("client_id"), inner.get("client_secret")
    if not cid or not secret or not cid.endswith(".apps.googleusercontent.com"):
        raise DriveError("That JSON has no client_id/client_secret. Download it from the OAuth client "
                         "you created (Credentials page, download icon).")
    if "web" in j:
        raise DriveError("That client is a 'Web application'. Create one of type 'Desktop app' instead, "
                         "so Google accepts the sign-in coming back to localhost.")
    return {"client_id": cid, "client_secret": secret}


def save_client(raw_json: str = "", api_key: str = None) -> dict:
    current = _read(client_file()) or {}
    if raw_json.strip():
        new = parse_client(raw_json)
        if new["client_id"] != current.get("client_id") and os.path.exists(token_file()):
            os.remove(token_file())  # a sign-in belongs to one client
        current.update(new)
    if api_key is not None:
        key = api_key.strip()
        if key and not re.fullmatch(r"AIza[0-9A-Za-z_\-]{20,}", key):
            raise DriveError("An API key starts with AIza. Copy it from the Credentials page.")
        current["api_key"] = key
    if not current.get("client_id"):
        raise DriveError("Paste the OAuth client JSON first.")
    _write(client_file(), current)
    return current


def load_client():
    return _read(client_file())


def project_number(client_id: str) -> str:
    # Client IDs look like 123456789012-abc...apps.googleusercontent.com; the number is the
    # Cloud project number, which the folder picker needs as its app ID.
    return client_id.split("-", 1)[0] if client_id else ""


# ---------- Sign-in ----------

_pending = {}  # state -> (code_verifier, redirect_uri, created)


def login_url(redirect_uri: str) -> str:
    client = load_client()
    if not client:
        raise DriveError("Set up Google sign-in in Settings first.")
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    now = time.time()
    for k in [k for k, v in _pending.items() if now - v[2] > 900]:
        del _pending[k]
    _pending[state] = (verifier, redirect_uri, now)
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",  # always hand back a refresh token
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })


def finish_login(code: str, state: str):
    if state not in _pending:
        raise DriveError("That sign-in link expired. Click Sign in with Google again.")
    verifier, redirect_uri, _ = _pending.pop(state)
    client = load_client()
    r = http.post(TOKEN_URL, data={
        "code": code,
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
        "code_verifier": verifier,
    }, timeout=30)
    if r.status_code != 200:
        raise DriveError(f"Google didn't accept the sign-in: {_err_text(r)}")
    tok = r.json()
    if "https://www.googleapis.com/auth/drive.file" not in tok.get("scope", ""):
        raise DriveError("Google signed you in but without Drive access. Sign in again and leave the "
                         "Drive box ticked.")
    _store_token(tok)
    try:
        about = _api("GET", f"{API}/about", params={"fields": "user(emailAddress,displayName)"})
        saved = _read(token_file())
        saved["email"] = about["user"].get("emailAddress", "")
        _write(token_file(), saved)
    except DriveError:
        pass


def _store_token(tok, keep_refresh=None):
    saved = _read(token_file()) or {}
    saved.update({
        "access_token": tok["access_token"],
        "expires_at": time.time() + int(tok.get("expires_in", 3600)),
    })
    if tok.get("refresh_token") or keep_refresh:
        saved["refresh_token"] = tok.get("refresh_token") or keep_refresh
    _write(token_file(), saved)


def access_token() -> str:
    tok = _read(token_file())
    client = load_client()
    if not tok or not client:
        raise NotSignedIn("Not signed in to Google. Sign in on the Settings tab.")
    if tok.get("expires_at", 0) - 60 > time.time():
        return tok["access_token"]
    if not tok.get("refresh_token"):
        raise NotSignedIn("Your Google sign-in expired. Sign in again on the Settings tab.")
    r = http.post(TOKEN_URL, data={
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "refresh_token": tok["refresh_token"],
        "grant_type": "refresh_token",
    }, timeout=30)
    if r.status_code != 200:
        if "invalid_grant" in r.text:
            os.remove(token_file())
            raise NotSignedIn("Your Google sign-in expired or was removed. Sign in again on the Settings tab. "
                              "(If this happens every week, publish the app on the OAuth consent screen; "
                              "see the README.)")
        raise DriveError(f"Couldn't refresh the Google sign-in: {_err_text(r)}")
    _store_token(r.json(), keep_refresh=tok["refresh_token"])
    return _read(token_file())["access_token"]


def logout():
    tok = _read(token_file())
    if tok:
        try:
            http.post(REVOKE_URL, data={"token": tok.get("refresh_token") or tok["access_token"]}, timeout=15)
        except requests.RequestException:
            pass
        os.remove(token_file())


# ---------- Drive calls ----------

def _err_text(r):
    try:
        j = r.json()
        e = j.get("error")
        if isinstance(e, dict):
            return e.get("message") or json.dumps(e)
        return j.get("error_description") or str(e)
    except ValueError:
        return f"{r.status_code} {r.text[:200]}"


def _api(method, url, **kw):
    headers = kw.pop("headers", {})
    headers["Authorization"] = f"Bearer {access_token()}"
    try:
        r = http.request(method, url, headers=headers, timeout=60, **kw)
    except requests.RequestException as e:
        raise DriveError(f"Couldn't reach Google Drive: {e}")
    if r.status_code == 401:
        raise NotSignedIn("Google rejected the sign-in. Sign in again on the Settings tab.")
    if r.status_code >= 400:
        err = DriveError(_err_text(r))
        err.status = r.status_code
        raise err
    return r.json() if r.content else {}


def folder_id_from(text: str) -> str:
    """A folder ID, or a Drive folder link like .../drive/folders/<id>?usp=sharing."""
    text = text.strip()
    m = re.search(r"/folders/([A-Za-z0-9_\-]+)", text) or re.search(r"[?&]id=([A-Za-z0-9_\-]+)", text)
    fid = m.group(1) if m else text
    if not re.fullmatch(r"[A-Za-z0-9_\-]{10,}", fid):
        raise DriveError("Paste the folder's link from Drive, or the ID at the end of it.")
    return fid


def get_folder(folder_id: str) -> dict:
    try:
        f = _api("GET", f"{API}/files/{folder_id}", params={
            "fields": "id,name,mimeType,webViewLink,trashed", "supportsAllDrives": "true"})
    except DriveError as e:
        if getattr(e, "status", None) == 404:
            raise FolderNotAccessible(
                "The app can't see that folder yet. Google only lets it use folders it created or that "
                "you pick for it, so click Choose folder and pick it once.")
        raise
    if f.get("mimeType") != FOLDER_MIME:
        raise DriveError("That link is a file, not a folder.")
    if f.get("trashed"):
        raise DriveError("That folder is in the Drive trash.")
    return f


def create_folder(name=NEW_FOLDER_NAME) -> dict:
    return _api("POST", f"{API}/files", params={"fields": "id,name,webViewLink"},
                json={"name": name, "mimeType": FOLDER_MIME})


def export_name(dataset: str, fmt: str) -> str:
    base = os.path.splitext(datasets.DATASETS[dataset][0])[0]
    return base if fmt == "sheets" else base + ".csv"


def _find_existing(folder_id, name, fmt):
    mime_test = f"mimeType = '{SHEET_MIME}'" if fmt == "sheets" else f"mimeType != '{SHEET_MIME}'"
    q = f"name = '{name}' and '{folder_id}' in parents and trashed = false and {mime_test}"
    res = _api("GET", f"{API}/files", params={
        "q": q, "fields": "files(id,name,webViewLink,modifiedTime)", "orderBy": "modifiedTime desc",
        "supportsAllDrives": "true", "includeItemsFromAllDrives": "true", "pageSize": "10"})
    files = res.get("files", [])
    return files[0] if files else None


def _multipart(metadata: dict, content: bytes):
    boundary = "chipfantasy" + secrets.token_hex(8)
    body = (
        f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
        f"{json.dumps(metadata)}\r\n"
        f"--{boundary}\r\nContent-Type: text/csv; charset=UTF-8\r\n\r\n"
    ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
    return body, {"Content-Type": f"multipart/related; boundary={boundary}"}


def upload_one(folder_id: str, dataset: str, fmt: str) -> dict:
    path = data_path(datasets.DATASETS[dataset][0])
    with open(path, "rb") as f:
        content = f.read()
    name = export_name(dataset, fmt)
    existing = _find_existing(folder_id, name, fmt)
    params = {"uploadType": "multipart", "fields": "id,name,webViewLink", "supportsAllDrives": "true"}
    if existing:
        body, headers = _multipart({}, content)
        f = _api("PATCH", f"{UPLOAD}/files/{existing['id']}", params=params, data=body, headers=headers)
        action = "updated"
    else:
        meta = {"name": name, "parents": [folder_id]}
        if fmt == "sheets":
            meta["mimeType"] = SHEET_MIME
        body, headers = _multipart(meta, content)
        f = _api("POST", f"{UPLOAD}/files", params=params, data=body, headers=headers)
        action = "created"
    return {"dataset": dataset, "name": name, "action": action, "link": f.get("webViewLink")}


def export(names: list, fmt: str) -> dict:
    if fmt not in FORMATS:
        raise DriveError("Pick CSV or Google Sheets.")
    names = [n for n in datasets.DATASETS if n in names]
    if not names:
        raise DriveError("Pick at least one file to export.")
    settings = load_settings()
    folder = get_folder(settings["drive_folder_id"])
    results = []
    for n in names:
        if not os.path.exists(data_path(datasets.DATASETS[n][0])):
            results.append({"dataset": n, "name": export_name(n, fmt), "action": "skipped",
                            "message": "No data yet. Refresh it first."})
            continue
        try:
            results.append(upload_one(folder["id"], n, fmt))
        except NotSignedIn:
            raise
        except DriveError as e:
            results.append({"dataset": n, "name": export_name(n, fmt), "action": "failed", "message": str(e)})
    return {"folder": {"id": folder["id"], "name": folder.get("name"), "link": folder.get("webViewLink")},
            "results": results}


# ---------- Status for the page ----------

def status() -> dict:
    s = load_settings()
    client = load_client() or {}
    tok = _read(token_file()) or {}
    files = []
    for name, (fname, step) in datasets.DATASETS.items():
        path = data_path(fname)
        files.append({"id": name, "label": LABELS.get(name, name), "step": step,
                      "exists": os.path.exists(path),
                      "updated": os.path.getmtime(path) if os.path.exists(path) else None})
    return {
        "configured": bool(client.get("client_id")),
        "client_id": client.get("client_id", ""),
        "has_api_key": bool(client.get("api_key")),
        "signed_in": bool(tok.get("refresh_token") or tok.get("access_token")),
        "email": tok.get("email", ""),
        "folder_id": s["drive_folder_id"],
        "folder_name": s.get("drive_folder_name", ""),
        "format": s["drive_format"],
        "files": files,
    }


def picker_config() -> dict:
    client = load_client() or {}
    if not client.get("api_key"):
        raise DriveError("The folder picker needs an API key. Add one under Google Drive in Settings.")
    return {"access_token": access_token(), "api_key": client["api_key"],
            "app_id": project_number(client.get("client_id", "")),
            "folder_id": load_settings()["drive_folder_id"]}
