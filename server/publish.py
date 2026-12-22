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
from .config import (ALL_TIME, DATA_DIR, DEFAULTS, PUBLISH_DIR, ROOT, VIEWER_DIST, data_path, load_settings,
                     save_settings, seasons)
from .refresh import alltime_stale, build_alltime

WEB = os.path.join(ROOT, "web")
STEPS = {
    "build": "Build the viewer site",
    "stage": "Gather the latest data",
    "project": "Check the Cloudflare Pages project",
    "upload": "Upload to Cloudflare",
}
STEP_ORDER = ["build", "stage", "project", "upload"]
GITHUB_STEPS = {
    "build": STEPS["build"],
    "stage": STEPS["stage"],
    "push": "Push to GitHub (a GitHub Action uploads it to Cloudflare)",
}
GITHUB_STEP_ORDER = ["build", "stage", "push"]
SITE_BRANCH = "site"
GITHUB_DIR = os.path.join(DATA_DIR, "publish-github")

# Lives on the site branch next to public/: GitHub runs it on each push to that branch.
WORKFLOW = """\
# Written by Chip Fantasy's Publish button (server/publish.py). Each publish replaces this
# branch. It uploads public/ to Cloudflare Pages from GitHub's servers.
# Needs repository secrets CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID.
name: Deploy to Cloudflare Pages
on:
  push:
    branches: [site]
  workflow_dispatch:
concurrency:
  group: cloudflare-pages
  cancel-in-progress: true
jobs:
  deploy:
    runs-on: ubuntu-latest
    env:
      CLOUDFLARE_API_TOKEN: ${{{{ secrets.CLOUDFLARE_API_TOKEN }}}}
      CLOUDFLARE_ACCOUNT_ID: ${{{{ secrets.CLOUDFLARE_ACCOUNT_ID }}}}
    steps:
      - uses: actions/checkout@v6
      - uses: actions/setup-node@v6
        with:
          node-version: 24
      - name: Create the Pages project if it's missing
        run: npx --yes wrangler@4 pages project create {project} --production-branch main || true
      - name: Upload
        run: npx --yes wrangler@4 pages deploy public --project-name {project} --branch main --commit-dirty=true
"""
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
                "wrangler's log is at the end of the log below. If it keeps happening, switch Settings > "
                "Publish to \"Through GitHub\", which uploads from GitHub's servers instead.")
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
    if settings.get("cf_method") == "github":
        # The Cloudflare token and account ID live in GitHub's secrets instead.
        return [] if PROJECT_NAME.match(settings.get("cf_project") or "") else ["project name"]
    if not settings.get("cf_account_id"):
        out.append("Cloudflare account ID")
    if not settings.get("cf_api_token"):
        out.append("Cloudflare API token")
    if not PROJECT_NAME.match(settings.get("cf_project") or ""):
        out.append("project name")
    return out


def stage(dest=PUBLISH_DIR, viewer_dist=VIEWER_DIST, settings=None):
    """Build the folder that gets uploaded: the viewer site plus data/ (JSON for the
    pages, CSV for downloads, status.json). Each season with data gets data/<year>/; the
    current season is also copied to data/ itself, where links from before seasons point.
    Returns the current season's dataset names included."""
    settings = {**DEFAULTS, **settings} if settings else load_settings()
    if not os.path.exists(os.path.join(viewer_dist, "index.html")):
        raise PublishError("The viewer site hasn't been built.")
    datasets.migrate(settings)
    if os.path.exists(dest):
        shutil.rmtree(dest)
    shutil.copytree(viewer_dist, dest)
    data_dir = os.path.join(dest, "data")
    os.makedirs(data_dir, exist_ok=True)
    current = str(settings["season"])

    def write_season(year, out_dir):
        os.makedirs(out_dir, exist_ok=True)
        included = []
        for name, (fname, _step) in datasets.tables(year).items():
            rows = datasets.read_rows(name, year)
            if rows is None:
                continue
            with open(os.path.join(out_dir, f"{name}.json"), "w", encoding="utf-8") as f:
                json.dump(rows, f, separators=(",", ":"))
            shutil.copyfile(data_path(fname, year), os.path.join(out_dir, fname))
            included.append(name)
        return included

    published = []
    for year, info in seasons(settings).items():
        if not datasets.has_data(year):
            continue
        names = write_season(year, os.path.join(data_dir, year))
        summary = datasets.summary(year)
        published.append({
            "year": year,
            "league_id": info["league_id"],
            "current": info["current"],
            "datasets": {n: {**summary[n], "file": datasets.DATASETS[n][0]} for n in names},
        })
    if not published:
        raise PublishError("There's no league data to publish yet. Click Refresh league data first.")
    included = write_season(current, data_dir) if datasets.has_data(current) else []

    # All time, in data/all/.
    alltime = None
    if datasets.has_data(ALL_TIME):
        names = write_season(ALL_TIME, os.path.join(data_dir, ALL_TIME))
        summary = datasets.summary(ALL_TIME)
        alltime = {"datasets": {n: {**summary[n], "file": datasets.ALLTIME_DATASETS[n][0]} for n in names}}

    # The season people see first: the current one, or the newest with data if it has none yet.
    default = current if included else published[0]["year"]
    first = next(p for p in published if p["year"] == default)
    status = {
        "league_id": first["league_id"],
        "published": time.time(),
        "season": default,
        "seasons": published,
        "datasets": first["datasets"],
        "alltime": alltime,
    }
    with open(os.path.join(data_dir, "status.json"), "w", encoding="utf-8") as f:
        json.dump(status, f, indent=1)
    with open(os.path.join(dest, "_headers"), "w", encoding="utf-8") as f:
        f.write(HEADERS_FILE)
    return included or list(first["datasets"])


def stage_github(dest=GITHUB_DIR, site=PUBLISH_DIR, project="chip-fantasy"):
    """The site branch's contents: public/ (the staged site) and the workflow that uploads it."""
    if os.path.exists(dest):
        shutil.rmtree(dest)
    shutil.copytree(site, os.path.join(dest, "public"))
    wf = os.path.join(dest, ".github", "workflows")
    os.makedirs(wf)
    with open(os.path.join(wf, "deploy.yml"), "w", encoding="utf-8") as f:
        f.write(WORKFLOW.format(project=project))
    with open(os.path.join(dest, "README.md"), "w", encoding="utf-8") as f:
        f.write("# Published league site\n\nWritten by Chip Fantasy's Publish button; every publish "
                "replaces this branch. The code is on main.\n")


def github_actions_url(remote):
    """https://github.com/owner/repo/actions from an https or ssh remote URL, if it's GitHub."""
    m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", remote or "")
    return f"https://github.com/{m.group(1)}/{m.group(2)}/actions" if m else ""


def explain_push(out):
    low = out.lower()
    if "workflow" in low and ("scope" in low or "refusing to allow" in low):
        return ("GitHub refused the push because your login can't change workflow files. If you sign in "
                "with the GitHub CLI, run: gh auth refresh -s workflow   then publish again.")
    if "could not read username" in low or "authentication failed" in low or "permission denied" in low:
        return ("GitHub didn't accept your login for the push. Check that git push works in this folder, "
                "then publish again.")
    return "Pushing to GitHub failed. The log has git's answer."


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
        github = settings.get("cf_method") == "github"
        steps, order = (GITHUB_STEPS, GITHUB_STEP_ORDER) if github else (STEPS, STEP_ORDER)
        missing = missing_settings(settings)
        if missing:
            raise ValueError("Fill in the " + ", ".join(missing) + " under Settings > Publish first.")
        with self.lock:
            if self.state == "running":
                raise RuntimeError("Already publishing.")
            self.state = "running"
            self.steps = [{"id": s, "label": steps[s], "state": "waiting", "seconds": None}
                          for s in order]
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

    def _cmd(self, cmd, env=None, secret=None, cwd=WEB):
        """Run a command (in web/ unless told otherwise), log its output, return (exit code, output)."""
        shown = " ".join(os.path.basename(c) if i == 0 else c for i, c in enumerate(cmd))
        self._add(f"$ {shown}")
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE,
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
            if not os.path.isdir(os.path.join(WEB, "node_modules")) or (
                    not _wrangler() and settings.get("cf_method") != "github"):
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
            if alltime_stale(settings):
                problem = build_alltime(settings)
                if problem:
                    self._add(f"The all-time stats couldn't be updated: {problem}")
            included = stage(settings=settings)
            self._add("Including: " + ", ".join(f"{datasets.DATASETS[n][0]}" for n in included))
            others = sorted(y for y in os.listdir(os.path.join(PUBLISH_DIR, "data"))
                            if y.isdigit() and y != str(settings["season"]))
            if others:
                self._add("Older seasons: " + ", ".join(others))
            if os.path.isdir(os.path.join(PUBLISH_DIR, "data", ALL_TIME)):
                self._add("All-time stats: yes")
            self._set_step(i, state="done", seconds=round(time.time() - t0))

            if settings.get("cf_method") == "github":
                i = 2
                return self._push_github(settings, i)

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

    def _push_github(self, settings, i):
        """Push the staged site to the repo's site branch; GitHub's Action uploads it."""
        t0 = time.time()
        self._set_step(i, state="running")
        git = shutil.which("git")
        if not git:
            raise PublishError("Publishing through GitHub needs git.")
        remote = subprocess.run([git, "-C", ROOT, "remote", "get-url", "--push", "origin"],
                                capture_output=True, text=True).stdout.strip()
        if not remote:
            raise PublishError("This folder has no GitHub remote (origin) to push to.")

        def ident(key, default):
            v = subprocess.run([git, "-C", ROOT, "config", key], capture_output=True, text=True).stdout.strip()
            return v or default

        project = settings["cf_project"]
        stage_github(project=project)
        name, email = ident("user.name", "Chip Fantasy"), ident("user.email", "chipfantasy@localhost")
        g = [git, "-c", f"user.name={name}", "-c", f"user.email={email}"]
        for cmd in (g + ["init", "-q"], g + ["checkout", "-q", "-b", SITE_BRANCH], g + ["add", "-A"],
                    g + ["commit", "-q", "-m", "Publish from Chip Fantasy"]):
            code, out = self._cmd(cmd, cwd=GITHUB_DIR)
            if code:
                raise PublishError("Preparing the GitHub push failed. The log has git's answer.")
        # The branch only ever holds the latest copy, so replace it rather than add history.
        code, out = self._cmd(g + ["push", "--force", remote, f"HEAD:refs/heads/{SITE_BRANCH}"], cwd=GITHUB_DIR)
        if code:
            raise PublishError(explain_push(out))
        self._set_step(i, state="done", seconds=round(time.time() - t0))

        url = settings.get("cf_url") or f"https://{project}.pages.dev"
        actions = github_actions_url(remote)
        save_settings({"cf_last_publish": time.time(), "cf_url": url})
        with self.lock:
            self.url = url
        self._finish("done", "Pushed to GitHub. Its Action uploads the site to Cloudflare in about a minute"
                     + (f"; progress is at {actions}" if actions else "") + ".")


JOB = PublishJob()
