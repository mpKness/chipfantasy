"""Publish: put a read-only copy of the site and the latest data on Cloudflare Pages.

Nothing is scraped here. It takes the CSVs the last refresh left in app_data/,
builds the viewer version of the React site (no Refresh button, no Settings,
reads data/*.json instead of the API), puts both in app_data/publish/ and
uploads that folder with Cloudflare's own tool, wrangler (installed with the
site's other npm packages).

Only the league data files and the built site go up. The Yahoo cookie, settings
and Cloudflare token never leave this computer.
"""

import json
import os
import re
import shutil
import subprocess
import threading
import time

from . import datasets
from .config import (DATA_DIR, PUBLISH_DIR, ROOT, VIEWER_DIST, data_path, load_settings,
                     save_settings)

WEB = os.path.join(ROOT, "web")
STEPS = {
    "build": "Build the viewer site",
    "stage": "Gather the latest data",
    "project": "Check the Cloudflare Pages project",
    "upload": "Upload to Cloudflare",
}
STEP_ORDER = ["build", "stage", "project", "upload"]
MAX_LOG = 2000
PROJECT_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,56}[a-z0-9]$")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
LOG_PATH = re.compile(r'Logs were written to "([^"]+)"')
DEPLOY_URL = re.compile(r"https://[a-z0-9]+\.([a-z0-9-]+)\.pages\.dev")

HEADERS_FILE = """\
/*
  X-Robots-Tag: noindex
/data/*
  Cache-Control: no-cache
"""


class PublishError(Exception):
    pass


def explain(out, fallback):
    """A plain-English reason for a failed wrangler command."""
    low = out.lower()
    if "fetch failed" in low or "enotfound" in low or "econnrefused" in low:
        return "Couldn't reach Cloudflare. Check your internet connection and try again."
    if "authentication" in low or "[code: 10000]" in low or "[code: 9109]" in low or "unauthorized" in low:
        return ("Cloudflare didn't accept the API token or account ID. Check them under Settings > "
                "Publish (the token needs the Account · Cloudflare Pages · Edit permission).")
    if "failed to upload files" in low:
        return ("Cloudflare accepted the token, but the file upload kept dropping. That's usually the network "
                "(a VPN, firewall or WSL's network settings cutting off larger uploads). The reason from "
                "wrangler's log is at the end of the log below.")
    return fallback


def failure_details(out, max_lines=40):
    """wrangler hides why an upload failed ("Error: {}"); its debug log file has the real
    error. Return the lines around each "failed:" entry in that file."""
    m = LOG_PATH.search(out)
    if not m or not os.path.exists(m.group(1)):
        return []
    with open(m.group(1), encoding="utf-8", errors="replace") as f:
        lines = [ANSI.sub("", l.rstrip("\n")) for l in f]
    keep = set()
    for i, line in enumerate(lines):
        if "failed:" in line or "cause" in line.lower():
            keep.update(range(i, min(i + 12, len(lines))))
    picked = [lines[i] for i in sorted(keep)]
    return picked[-max_lines:]


def missing_settings(settings):
    """What still has to be filled in under Settings > Publish, as a list of labels."""
    out = []
    if not settings.get("cf_account_id"):
        out.append("Cloudflare account ID")
    if not settings.get("cf_api_token"):
        out.append("Cloudflare API token")
    if not PROJECT_NAME.match(settings.get("cf_project") or ""):
        out.append("project name")
    return out


def stage(dest=PUBLISH_DIR, viewer_dist=VIEWER_DIST, settings=None):
    """Build the folder that gets uploaded: the viewer site plus data/ (JSON for the
    pages, CSV for downloads, status.json). Returns the dataset names included."""
    settings = settings or load_settings()
    if not os.path.exists(os.path.join(viewer_dist, "index.html")):
        raise PublishError("The viewer site hasn't been built.")
    if os.path.exists(dest):
        shutil.rmtree(dest)
    shutil.copytree(viewer_dist, dest)
    data_dir = os.path.join(dest, "data")
    os.makedirs(data_dir, exist_ok=True)

    included = []
    summary = datasets.summary()
    for name, (fname, _step) in datasets.DATASETS.items():
        rows = datasets.read_rows(name)
        if rows is None:
            continue
        with open(os.path.join(data_dir, f"{name}.json"), "w", encoding="utf-8") as f:
            json.dump(rows, f, separators=(",", ":"))
        shutil.copyfile(data_path(fname), os.path.join(data_dir, fname))
        included.append(name)
    if not included:
        raise PublishError("There's no league data to publish yet. Click Refresh league data first.")

    status = {
        "league_id": settings["league_id"],
        "published": time.time(),
        "datasets": {n: {**summary[n], "file": datasets.DATASETS[n][0]} for n in included},
    }
    with open(os.path.join(data_dir, "status.json"), "w", encoding="utf-8") as f:
        json.dump(status, f, indent=1)
    with open(os.path.join(dest, "_headers"), "w", encoding="utf-8") as f:
        f.write(HEADERS_FILE)
    return included


def site_url(output, project):
    """The site's pages.dev address, from wrangler's "Deployment complete" line."""
    m = DEPLOY_URL.search(output)
    return f"https://{m.group(1)}.pages.dev" if m else f"https://{project}.pages.dev"


def _npm():
    npm = shutil.which("npm")
    if not npm:
        raise PublishError("Publishing needs Node.js (it builds the site and runs Cloudflare's "
                           "uploader). Install the LTS version from https://nodejs.org.")
    return npm


def _wrangler():
    bin_dir = os.path.join(WEB, "node_modules", ".bin")
    for name in ("wrangler.cmd", "wrangler") if os.name == "nt" else ("wrangler",):
        path = os.path.join(bin_dir, name)
        if os.path.exists(path):
            return path
    return None


class PublishJob:
    def __init__(self):
        self.lock = threading.Lock()
        self.state = "idle"     # idle | running | done | failed
        self.steps = []
        self.log = []
        self.started = None
        self.finished = None
        self.message = ""
        self.url = ""

    def snapshot(self, since=0):
        with self.lock:
            return {
                "state": self.state,
                "steps": [dict(s) for s in self.steps],
                "log": self.log[since:],
                "log_total": len(self.log),
                "started": self.started,
                "finished": self.finished,
                "message": self.message,
                "url": self.url,
            }

    def start(self, wait=False, echo=False):
        settings = load_settings()
        missing = missing_settings(settings)
        if missing:
            raise ValueError("Fill in the " + ", ".join(missing) + " under Settings > Publish first.")
        with self.lock:
            if self.state == "running":
                raise RuntimeError("Already publishing.")
            self.state = "running"
            self.steps = [{"id": s, "label": STEPS[s], "state": "waiting", "seconds": None}
                          for s in STEP_ORDER]
            self.log = []
            self.started = time.time()
            self.finished = None
            self.message = ""
            self.url = ""
            self._echo = echo
        t = threading.Thread(target=self._run, args=(settings,), daemon=True)
        t.start()
        if wait:
            t.join()

    def _add(self, line):
        if getattr(self, "_echo", False):
            print(line, flush=True)
        with self.lock:
            self.log.append(line)
            if len(self.log) > MAX_LOG:
                del self.log[: len(self.log) - MAX_LOG]

    def _set_step(self, i, **kw):
        with self.lock:
            self.steps[i].update(kw)

    def _finish(self, state, message):
        with self.lock:
            self.state = state
            self.message = message
            self.finished = time.time()
            for s in self.steps:
                if s["state"] in ("waiting", "running"):
                    s["state"] = "skipped" if s["state"] == "waiting" else "failed"

    def _cmd(self, cmd, env=None, secret=None):
        """Run a command in web/, log its output, return (exit code, output)."""
        shown = " ".join(os.path.basename(c) if i == 0 else c for i, c in enumerate(cmd))
        self._add(f"$ {shown}")
        proc = subprocess.Popen(cmd, cwd=WEB, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                text=True, encoding="utf-8", errors="replace", bufsize=1)
        out = []
        for line in proc.stdout:
            line = ANSI.sub("", line.rstrip("\n"))
            if secret:
                line = line.replace(secret, "***")
            out.append(line)
            self._add(line)
        return proc.wait(), "\n".join(out)

    def _run(self, settings):
        os.makedirs(DATA_DIR, exist_ok=True)
        project = settings["cf_project"]
        token = settings["cf_api_token"]
        cf_env = dict(os.environ, CLOUDFLARE_API_TOKEN=token,
                      CLOUDFLARE_ACCOUNT_ID=settings["cf_account_id"],
                      WRANGLER_SEND_METRICS="false", WRANGLER_HIDE_BANNER="true", CI="true", NO_COLOR="1", FORCE_COLOR="0",
                      # WSL often has IPv6 addresses it can't route, and Node gives each address
                      # only 250 ms before trying the next: prefer IPv4 and wait longer.
                      NODE_OPTIONS=(os.environ.get("NODE_OPTIONS", "") + " --dns-result-order=ipv4first"
                                    " --network-family-autoselection-attempt-timeout=2000").strip())
        i = 0
        try:
            npm = _npm()

            # 1. Build the viewer (also installs packages, wrangler included, if needed).
            t0 = time.time()
            self._set_step(i, state="running")
            if not os.path.isdir(os.path.join(WEB, "node_modules")) or not _wrangler():
                code, _ = self._cmd([npm, "install"])
                if code:
                    raise PublishError("npm install failed. The log has the error.")
            code, _ = self._cmd([npm, "run", "build:viewer"])
            if code:
                raise PublishError("Building the viewer site failed. The log has the error.")
            self._set_step(i, state="done", seconds=round(time.time() - t0))

            # 2. Stage site + data.
            i, t0 = 1, time.time()
            self._set_step(i, state="running")
            included = stage(settings=settings)
            self._add("Including: " + ", ".join(f"{datasets.DATASETS[n][0]}" for n in included))
            self._set_step(i, state="done", seconds=round(time.time() - t0))

            # 3. Create the Pages project the first time.
            i, t0 = 2, time.time()
            self._set_step(i, state="running")
            wrangler = _wrangler()
            if not wrangler:
                raise PublishError("Couldn't find wrangler in web/node_modules. Run npm install in web/.")
            code, out = self._cmd([wrangler, "pages", "project", "create", project,
                                   "--production-branch", "main"], env=cf_env, secret=token)
            if code and "already exists" not in out.lower() and "8000002" not in out:
                raise PublishError(explain(out, f"Couldn't create the Pages project {project}. "
                                                "The log has Cloudflare's answer."))
            self._add(f"Project {project} is ready." if code else f"Created the Pages project {project}.")
            self._set_step(i, state="done", seconds=round(time.time() - t0))

            # 4. Upload.
            i, t0 = 3, time.time()
            self._set_step(i, state="running")
            code, out = self._cmd([wrangler, "pages", "deploy", PUBLISH_DIR, "--project-name", project,
                                   "--branch", "main", "--commit-dirty=true",
                                   "--commit-message", "Publish from Chip Fantasy"],
                                  env=cf_env, secret=token)
            if code:
                details = failure_details(out)
                if details:
                    self._add("--- From wrangler's log file ---")
                    for line in details:
                        self._add(line.replace(token, "***") if token else line)
                raise PublishError(explain(out, "The upload failed. The log has Cloudflare's answer."))
            self._set_step(i, state="done", seconds=round(time.time() - t0))
        except PublishError as e:
            self._set_step(i, state="failed")
            return self._finish("failed", str(e))
        except Exception as e:  # unexpected: still end the job so the page doesn't spin
            self._set_step(i, state="failed")
            self._add(repr(e))
            return self._finish("failed", f"Publishing stopped: {e}")

        url = site_url(out, project)
        save_settings({"cf_last_publish": time.time(), "cf_url": url})
        with self.lock:
            self.url = url
        self._finish("done", "Published.")


JOB = PublishJob()
