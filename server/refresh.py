"""Runs the existing command-line scripts in the background to pull league data.

Each step is the same command you'd type by hand (main.py --season --source web,
draft.py, transactions.py), writing its CSVs into app_data/seasons/<year>/. Every refresh ends
with insights.py and validate.py, which only read those CSVs (no Yahoo). The output of the
scripts is kept as a log the web page shows while it runs.
"""

import os
import subprocess
import sys
import threading
import time

from . import datasets
from .config import DEFAULTS, ROOT, cookie_path, load_settings, season_dir
from .config import data_path as _data_path
from .config import seasons as all_seasons

STEPS = {
    "season": "Weekly matchups, players and injuries",
    "draft": "Draft grades",
    "transactions": "Pickups, drops and trades",
    "insights": "Luck, lineups, trades and season recaps (from the files above, no Yahoo)",
    "checks": "Data check (reads the files above, no Yahoo)",
}
STEP_ORDER = ["season", "draft", "transactions"]
# Runs after any refresh; not offered as its own checkbox.
AUTO_STEPS = ["insights", "checks"]
LOGIN_HINT = "cookie is missing or expired"
MAX_LOG = 3000


def step_command(step, settings, season=None):
    """The command for one step of a season's refresh (default: the current season). Each
    season has its own league ID and its own folder, app_data/seasons/<year>/."""
    settings = {**DEFAULTS, **settings}
    known = all_seasons(settings)
    season = str(season or settings["season"])
    if season not in known:
        raise ValueError(f"Season {season} isn't set up. Add its league ID under Settings > Seasons.")
    info = known[season]

    def data_path(name):
        return _data_path(name, season)

    py = [sys.executable, "-u"]
    lid = info["league_id"]
    playoffs = ["--playoff-start-week", str(info["playoff_start_week"])]
    common = ["--league-id", lid, "--cookie-file", cookie_path(settings), "--year", season]
    if step == "season":
        return py + ["main.py", "--season", "--source", "web", *common,
                     "--matchups-out", data_path("matchups.csv"),
                     "--players-out", data_path("players.csv"),
                     "--injuries-out", data_path("injuries.csv"), *playoffs]
    if step == "draft":
        return py + ["draft.py", *common,
                     "--picks-out", data_path("draft_picks.csv"),
                     "--grades-out", data_path("draft_grades.csv")]
    if step == "transactions":
        return py + ["transactions.py", *common,
                     "--players-csv", data_path("players.csv"),
                     "--moves-out", data_path("transactions.csv"),
                     "--teams-out", data_path("transaction_teams.csv")]
    if step == "insights":
        return py + ["insights.py", "--league-id", lid, "--year", season,
                     "--matchups-csv", data_path("matchups.csv"),
                     "--players-csv", data_path("players.csv"),
                     "--luck-out", data_path("luck.csv"),
                     "--lineups-out", data_path("lineups.csv"),
                     "--schedules-out", data_path("schedules.csv"),
                     "--positions-out", data_path("positions.csv"),
                     "--draft-picks-csv", data_path("draft_picks.csv"),
                     "--transactions-csv", data_path("transactions.csv"),
                     "--sources-out", data_path("sources.csv"),
                     "--trades-out", data_path("trades.csv"),
                     "--draft-grades-csv", data_path("draft_grades.csv"),
                     "--transaction-teams-csv", data_path("transaction_teams.csv"),
                     "--injuries-csv", data_path("injuries.csv"),
                     "--recap-out", data_path("recap.csv")]
    if step == "checks":
        return py + ["validate.py", "--league-id", lid, *playoffs,
                     "--matchups-csv", data_path("matchups.csv"),
                     "--players-csv", data_path("players.csv"),
                     "--checks-out", data_path("data_checks.csv"), "--strict"]
    raise ValueError(step)


class RefreshJob:
    def __init__(self):
        self.lock = threading.Lock()
        self.state = "idle"     # idle | running | done | warning | failed | login | cancelled
        self.steps = []         # [{"id", "label", "state", "seconds"}]
        self.log = []
        self.started = None
        self.finished = None
        self.message = ""
        self.season = None      # the season being refreshed, e.g. "2026"
        self._proc = None
        self._cancel = False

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
                "season": self.season,
            }

    def start(self, steps, season=None):
        steps = [s for s in STEP_ORDER if s in steps]
        if not steps:
            raise ValueError("Pick at least one thing to refresh.")
        settings = load_settings()
        season = str(season or settings["season"])
        if season not in all_seasons(settings):
            raise ValueError(f"Season {season} isn't set up. Add its league ID under Settings > Seasons.")
        steps += AUTO_STEPS
        with self.lock:
            if self.state == "running":
                raise RuntimeError("A refresh is already running.")
            self.state = "running"
            self.steps = [{"id": s, "label": STEPS[s], "state": "waiting", "seconds": None}
                          for s in steps]
            self.log = []
            self.started = time.time()
            self.finished = None
            self.message = ""
            self.season = season
            self._cancel = False
        threading.Thread(target=self._run, daemon=True).start()

    def cancel(self):
        with self.lock:
            self._cancel = True
            proc = self._proc
        if proc and proc.poll() is None:
            proc.terminate()

    def _add(self, line):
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
            self._proc = None
            for s in self.steps:
                if s["state"] == "waiting":
                    s["state"] = "skipped"

    def _run(self):
        settings = load_settings()
        season = self.season
        datasets.migrate(settings)
        os.makedirs(season_dir(season), exist_ok=True)

        def data_path(name):
            return _data_path(name, season)
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        warnings = []
        for i, step in enumerate(s["id"] for s in list(self.steps)):
            if self._cancel:
                return self._finish("cancelled", "Refresh cancelled.")
            if step in AUTO_STEPS and not (os.path.exists(data_path("matchups.csv"))
                                           and os.path.exists(data_path("players.csv"))):
                self._set_step(i, state="skipped")
                continue
            self._set_step(i, state="running")
            self._add(f"=== {STEPS[step]} ===")
            t0 = time.time()
            login_failed = False
            try:
                proc = subprocess.Popen(
                    step_command(step, settings, season), cwd=ROOT, env=env,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace", bufsize=1,
                )
            except OSError as e:
                self._set_step(i, state="failed")
                return self._finish("failed", f"Couldn't start {step}: {e}")
            with self.lock:
                self._proc = proc
            for line in proc.stdout:
                line = line.rstrip("\n")
                self._add(line)
                if LOGIN_HINT in line or "No cookie file" in line \
                        or "doesn't look like a Cookie header" in line:
                    login_failed = True
            code = proc.wait()
            secs = round(time.time() - t0)
            if self._cancel:
                self._set_step(i, state="cancelled", seconds=secs)
                return self._finish("cancelled", "Refresh cancelled.")
            if login_failed:
                self._set_step(i, state="failed", seconds=secs)
                return self._finish("login", "No Yahoo cookie is saved, or Yahoo didn't accept it. Paste a fresh one "
                                             "in Settings and refresh again.")
            if code != 0:
                # main.py exits 1 when some weeks failed but still writes the rest.
                if step == "season" and os.path.exists(data_path("players.csv")):
                    self._set_step(i, state="warning", seconds=secs)
                    warnings.append("Some weeks failed; see the log for which ones.")
                    continue
                if step == "checks":
                    self._set_step(i, state="warning", seconds=secs)
                    warnings.append("The data check found problems; see the Data check tab.")
                    continue
                if step in AUTO_STEPS:
                    self._set_step(i, state="warning", seconds=secs)
                    warnings.append(f"{STEPS[step]} didn't finish; see the log.")
                    continue
                self._set_step(i, state="failed", seconds=secs)
                return self._finish("failed", f"{STEPS[step]} failed. The log below has the error.")
            self._set_step(i, state="done", seconds=secs)
        if warnings:
            self._finish("warning", " ".join(warnings))
        else:
            self._finish("done", "All done.")


JOB = RefreshJob()
