"""Paths and settings shared by the web app's backend."""

import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "app_data")
WEB_DIST = os.path.join(ROOT, "web", "dist")
VIEWER_DIST = os.path.join(ROOT, "web", "dist-viewer")
PUBLISH_DIR = os.path.join(DATA_DIR, "publish")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")

DEFAULTS = {
    "league_id": os.getenv("YAHOO_LEAGUE_ID", "199661"),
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


def data_path(name: str) -> str:
    return os.path.join(DATA_DIR, name)
