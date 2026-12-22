"""Runs the existing command-line scripts in the background to pull league data.

Each step is the same command you'd type by hand (main.py --season --source web,
draft.py, transactions.py), writing its CSVs into app_data/seasons/<year>/. Every refresh ends
with insights.py, playoffs.py and validate.py, then alltime.py over every season; those only
read the CSVs (no Yahoo). The output of the
scripts is kept as a log the web page shows while it runs.
"""

import os
import subprocess
import sys
import threading
import time

from . import datasets
from .config import ALL_TIME, DEFAULTS, ROOT, cookie_path, load_settings, names_path, season_dir
from .config import data_path as _data_path
from .config import seasons as all_seasons

STEPS = {
    "season": "Weekly matchups, players and injuries",
    "draft": "Draft grades",
    "transactions": "Pickups, drops and trades",
    "insights": "Luck, lineups, trades and season recaps (from the files above, no Yahoo)",
    "playoffs": "Playoff bracket and what-if seeding (from the files above, no Yahoo)",
    "checks": "Data check (reads the files above, no Yahoo)",
    "alltime": "All-time stats (from every season's files, no Yahoo)",
}
STEP_ORDER = ["season", "draft", "transactions"]
# Runs after any refresh; not offered as its own checkbox.
AUTO_STEPS = ["insights", "playoffs", "checks"]
# Runs once at the very end, over every season with data.
FINAL_STEP = "alltime"
LOGIN_HINT = "cookie is missing or expired"
MAX_LOG = 3000


def step_command(step, settings, season=None):
    """The command for one step of a season's refresh (default: the current season). Each
    season has its own league ID and its own folder, app_data/seasons/<year>/."""
    settings = {**DEFAULTS, **settings}
    known = all_seasons(settings)
    if step == FINAL_STEP:
        return [sys.executable, "-u", "alltime.py",
                "--seasons-dir", os.path.dirname(season_dir("0")),
                "--years", ",".join(y for y in known if datasets.has_data(y)),
                "--names-file", names_path()] + [
            arg for name, (fname, _step) in datasets.ALLTIME_DATASETS.items()
            for arg in (f"--{name}-out", _data_path(fname, ALL_TIME))]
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
    if step == "playoffs":
        return py + ["playoffs.py", "--league-id", lid, *playoffs,
                     "--matchups-csv", data_path("matchups.csv"),
                     "--luck-csv", data_path("luck.csv"),
                     "--bracket-out", data_path("bracket.csv"),
                     "--whatif-out", data_path("whatif.csv")]
    if step == "checks":
        return py + ["validate.py", "--league-id", lid, *playoffs,
                     "--matchups-csv", data_path("matchups.csv"),
                     "--players-csv", data_path("players.csv"),
                     "--checks-out", data_path("data_checks.csv"), "--strict"]
    raise ValueError(step)


def build_alltime(settings=None):
    """Redo the all-time CSVs now, outside a refresh: after an update, a name correction or a
    change to the list of seasons. Returns "" or what went wrong. Takes about a second."""
    settings = settings or load_settings()
    if not any(os.path.exists(_data_path("matchups.csv", y)) for y in all_seasons(settings)):
        return ""
    r = subprocess.run(step_command(FINAL_STEP, settings), cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    return "" if r.returncode == 0 else (r.stderr or r.stdout).strip()[-500:]


def alltime_stale(settings=None):
    """True when a season's files, a name correction or alltime.py is newer than the all-time CSVs."""
    outs = [_data_path(f, ALL_TIME) for f, _step in datasets.ALLTIME_DATASETS.values()]
    if not all(os.path.exists(p) for p in outs):
        return True
    built = min(os.path.getmtime(p) for p in outs)
    inputs = [os.path.join(ROOT, "alltime.py"), names_path()] + [
        _data_path(f, y) for y in all_seasons(settings) for f, _step in datasets.DATASETS.values()]
    return any(os.path.getmtime(p) > built for p in inputs if os.path.exists(p))


class RefreshJob:
    def __init__(self):
        self.lock = threading.Lock()
        self.state = "idle"     # idle | running | done | warning | failed | login | cancelled
        self.steps = []         # [{"id", "label", "state", "seconds"}]
        self.log = []
        self.started = None
        self.finished = None
        self.message = ""
        self.season = None      # the season(s) being refreshed, e.g. "2026" or "2024, 2025"
        self.seasons = []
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

    def start(self, steps, season=None, seasons=None):
        """Refresh the picked steps for one season or several, oldest first (default: the
        current season). Each season gets its own steps, then insights and the data check."""
        steps = [s for s in STEP_ORDER if s in steps]
        if not steps:
            raise ValueError("Pick at least one thing to refresh.")
        settings = load_settings()
        known = all_seasons(settings)
        picked = [str(y) for y in (seasons or [season or settings["season"]])]
        for year in picked:
            if year not in known:
                raise ValueError(f"Season {year} isn't set up. Add its league ID under Settings > Seasons.")
        picked = sorted(set(picked))
        multi = len(picked) > 1
        with self.lock:
            if self.state == "running":
                raise RuntimeError("A refresh is already running.")
            self.state = "running"
            self.steps = [{"id": s, "season": year, "state": "waiting", "seconds": None,
                           "label": f"{year}: {STEPS[s]}" if multi else STEPS[s]}
                          for year in picked for s in steps + AUTO_STEPS]
            self.steps.append({"id": FINAL_STEP, "season": ALL_TIME, "state": "waiting", "seconds": None,
                               "label": STEPS[FINAL_STEP]})
            self.log = []
            self.started = time.time()
            self.finished = None
            self.message = ""
            self.season = picked[-1] if not multi else ", ".join(picked)
            self.seasons = picked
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
        datasets.migrate(settings)
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        warnings = []
        failed_seasons = []     # a step failed: skip the rest of that season, go on to the next
        multi = len(self.seasons) > 1
        for i, (step, season) in enumerate((s["id"], s["season"]) for s in list(self.steps)):
            if self._cancel:
                return self._finish("cancelled", "Refresh cancelled.")

            def data_path(name):
                return _data_path(name, season)

            if season in failed_seasons:
                continue  # left "waiting", which _finish shows as skipped
            os.makedirs(season_dir(season), exist_ok=True)
            label = f"{season}: {STEPS[step]}" if multi and step != FINAL_STEP else STEPS[step]
            if step == FINAL_STEP and not any(os.path.exists(_data_path("matchups.csv", y))
                                              for y in all_seasons(settings)):
                self._set_step(i, state="skipped")
                continue
            if step in AUTO_STEPS and not (os.path.exists(data_path("matchups.csv"))
                                           and os.path.exists(data_path("players.csv"))):
                self._set_step(i, state="skipped")
                continue
            self._set_step(i, state="running")
            self._add(f"=== {label} ===")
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
                # Every season uses the same cookie, so stop everything.
                self._set_step(i, state="failed", seconds=secs)
                return self._finish("login", "No Yahoo cookie is saved, or Yahoo didn't accept it. Paste a fresh one "
                                             "in Settings and refresh again.")
            if code != 0:
                # main.py exits 1 when some weeks failed but still writes the rest.
                if step == "season" and os.path.exists(data_path("players.csv")):
                    self._set_step(i, state="warning", seconds=secs)
                    warnings.append(f"Some {season} weeks failed; see the log for which ones.")
                    continue
                if step == "checks":
                    self._set_step(i, state="warning", seconds=secs)
                    warnings.append(f"The data check found problems in {season}; see the Data check tab.")
                    continue
                if step in AUTO_STEPS or step == FINAL_STEP:
                    self._set_step(i, state="warning", seconds=secs)
                    warnings.append(f"{label} didn't finish; see the log.")
                    continue
                self._set_step(i, state="failed", seconds=secs)
                if not multi:
                    return self._finish("failed", f"{STEPS[step]} failed. The log below has the error.")
                failed_seasons.append(season)
                warnings.append(f"{label} failed, so the rest of {season} was skipped; the log has the error.")
                continue
            self._set_step(i, state="done", seconds=secs)
        if failed_seasons and len(failed_seasons) == len(self.seasons):
            self._finish("failed", " ".join(warnings))
        elif warnings:
            self._finish("warning", " ".join(warnings))
        else:
            self._finish("done", "All done.")


JOB = RefreshJob()
