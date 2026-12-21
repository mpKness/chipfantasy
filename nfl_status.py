"""
Week-by-week NFL injury status, from the free nflverse data files.

Yahoo's pages only show each player's injury tag as of today, so to know
whether a player was hurt in, say, week 4 we use two public nflverse files:

  roster_weekly_<season>.csv  each player's roster status per week
                              (ACT active, INA inactive, RES reserve list:
                              IR / PUP / NFI, EXE exempt or suspended, ...)
  injuries_<season>.csv       the official weekly injury report
                              (Out / Doubtful / Questionable and the injury)

https://github.com/nflverse/nflverse-data. Files are cached in nfl_data/ and
re-downloaded when older than 12 hours.
"""

import csv
import os
import re
import time
import unicodedata
from collections import defaultdict
from datetime import date

import requests

RELEASES = "https://github.com/nflverse/nflverse-data/releases/download"
CACHE_DIR = "nfl_data"
MAX_AGE = 12 * 3600

# nflverse team codes that differ from Yahoo's.
TEAM_FIX = {"LA": "LAR", "JAC": "JAX", "WSH": "WAS", "LVR": "LV"}
POSITION_FIX = {"FB": "RB", "HB": "RB", "PK": "K"}
SUFFIX_RE = re.compile(r"\b(jr|sr|ii|iii|iv|v)\b")


def current_season(today: date = None) -> int:
    today = today or date.today()
    return today.year if today.month >= 3 else today.year - 1


def _norm_name(name: str) -> str:
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z ]", "", s.replace("-", " "))
    s = SUFFIX_RE.sub("", s)
    return " ".join(s.split())


def _norm_team(team: str) -> str:
    t = (team or "").upper()
    return TEAM_FIX.get(t, t)


def _download(name: str, url: str, cache_dir: str) -> str:
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, name)
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < MAX_AGE:
        return path
    resp = requests.get(url, timeout=60)
    resp.raise_for_status()
    with open(path, "wb") as f:
        f.write(resp.content)
    return path


def _read_csv(path: str):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class NflStatus:
    """Look up why a player missed a week. Build with load() or from rows (tests)."""

    def __init__(self, roster_rows, injury_rows):
        self.weeks = set()
        self.status = {}                 # (gsis, week) -> (status, abbr)
        self.report = {}                 # (gsis, week) -> (report_status, injury)
        self.by_yahoo = {}               # yahoo_id -> gsis
        self.by_name = defaultdict(set)  # (name, pos) -> {(gsis, team)}
        self.yahoo_pos = {}              # yahoo_id -> position (QB, RB, WR, TE, K)
        self.yahoo_team = {}             # (yahoo_id, week) -> team, e.g. "GB"
        for r in roster_rows:
            if r.get("game_type", "REG") not in ("REG", ""):
                continue
            gsis, week = r.get("gsis_id"), _int(r.get("week"))
            if not gsis or week is None:
                continue
            self.weeks.add(week)
            # A player can appear twice in a week (e.g. ACT then EXE). Keep the
            # most telling status: reserve/exempt beat inactive, which beats active.
            new = (r.get("status") or "", r.get("status_description_abbr") or "")
            old = self.status.get((gsis, week))
            if old is None or _rank(new[0]) > _rank(old[0]):
                self.status[(gsis, week)] = new
            if r.get("yahoo_id"):
                yid = str(r["yahoo_id"]).split(".")[0]
                self.by_yahoo[yid] = gsis
                pos = POSITION_FIX.get(r.get("position") or "", r.get("position") or "")
                if pos:
                    self.yahoo_pos[yid] = pos
                if r.get("team"):
                    self.yahoo_team[(yid, week)] = _norm_team(r["team"])
            self.by_name[(_norm_name(r.get("full_name")), r.get("position") or "")].add(
                (gsis, _norm_team(r.get("team"))))
        for r in injury_rows:
            if r.get("game_type", "REG") not in ("REG", ""):
                continue
            gsis, week = r.get("gsis_id"), _int(r.get("week"))
            if gsis and week is not None and r.get("report_status"):
                self.report[(gsis, week)] = (r["report_status"], r.get("report_primary_injury") or "")

    @classmethod
    def load(cls, season: int, cache_dir: str = CACHE_DIR):
        roster = _download(f"roster_weekly_{season}.csv",
                           f"{RELEASES}/weekly_rosters/roster_weekly_{season}.csv", cache_dir)
        injuries = _download(f"injuries_{season}.csv",
                             f"{RELEASES}/injuries/injuries_{season}.csv", cache_dir)
        return cls(_read_csv(roster), _read_csv(injuries))

    def gsis_for(self, yahoo_id, name, pos, team):
        yid = str(yahoo_id or "").rsplit(".", 1)[-1]
        if yid in self.by_yahoo:
            return self.by_yahoo[yid]
        matches = self.by_name.get((_norm_name(name), pos or ""), set())
        ids = {g for g, _ in matches}
        if len(ids) == 1:
            return next(iter(ids))
        on_team = {g for g, t in matches if t == _norm_team(team)}
        return next(iter(on_team)) if len(on_team) == 1 else None

    def player_info(self, yahoo_id, week):
        """(position, team that week) from the NFL rosters, "" where unknown. The team comes
        in nflverse's capitals ("CHI"); compare with _norm_team."""
        yid = str(yahoo_id or "").rsplit(".", 1)[-1]
        return self.yahoo_pos.get(yid, ""), self.yahoo_team.get((yid, week), "")

    def absence(self, yahoo_id, name, pos, team, week):
        """(is_injury, reason) for a player who didn't play, or (None, "") if unknown."""
        if week not in self.weeks or pos == "DEF":
            return None, ""
        gsis = self.gsis_for(yahoo_id, name, pos, team)
        if gsis is None:
            return None, ""
        status, abbr = self.status.get((gsis, week), ("", ""))
        report, injury = self.report.get((gsis, week), ("", ""))
        hurt = f" ({injury})" if injury else ""
        if status == "RES":
            label = {"R04": "PUP", "R05": "NFI", "R48": "IR, designated to return"}.get(abbr, "IR")
            return True, f"reserve list: {label}"
        if report and "not injury related" in injury.lower():
            return False, f"injury report: {report}{hurt}"
        if report:  # Out, Doubtful, or Questionable and then didn't play
            return True, f"injury report: {report}{hurt}"
        if status == "EXE":
            return False, "exempt/suspended"
        if status in ("ACT", "INA"):
            return False, "not on injury report"
        if status in ("CUT", "DEV", "RET", "TRD", "TRC", "TRT"):
            return False, "not on an active roster"
        return None, ""


    def injury_status(self, yahoo_id, name, pos, team, week):
        """(was_injured, label) for any player-week, played or not.

        was_injured is True if he was on the reserve list (IR/PUP/NFI) or on
        that week's injury report as Out, Doubtful or Questionable, False if
        neither, None if there is no NFL data for him that week. The label is
        e.g. "IR" or "Questionable (Hamstring)"."""
        if week not in self.weeks or pos == "DEF":
            return None, ""
        gsis = self.gsis_for(yahoo_id, name, pos, team)
        if gsis is None:
            return None, ""
        status, abbr = self.status.get((gsis, week), ("", ""))
        report, injury = self.report.get((gsis, week), ("", ""))
        if status == "RES":
            return True, {"R04": "PUP", "R05": "NFI", "R48": "IR, designated to return"}.get(abbr, "IR")
        if report and "not injury related" not in injury.lower():
            return True, f"{report} ({injury})" if injury else report
        return False, ""


def _rank(status):
    return {"RES": 3, "EXE": 3, "INA": 2, "ACT": 1}.get(status, 0)


def _int(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return None
