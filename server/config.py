"""Paths and settings shared by the web app's backend."""

import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "app_data")
WEB_DIST = os.path.join(ROOT, "web", "dist")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")

DEFAULTS = {
    "league_id": os.getenv("YAHOO_LEAGUE_ID", "199661"),
    "cookie_file": os.getenv("YAHOO_COOKIE_FILE", "yahoo_cookie.txt"),
    # Google Drive export (see server/gdrive.py)
    "drive_folder_id": "18ot9jZOqfGRqFSAq1jMOYvFar1_TSIat",
    "drive_folder_name": "",
    "drive_format": "csv",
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


def data_path(name: str) -> str:
    return os.path.join(DATA_DIR, name)
