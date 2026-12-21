"""
Shared rules for whether a matchup counts toward a team's record.

A matchup only has a winner once it's final. A week pulled before kickoff
shows 0-0 on Yahoo, and treating that as a tie gave every team an extra
game in its record. Playoff weeks don't count toward the regular-season
record either, which is what Yahoo's own standings show.

Used by main.py (API mode), yahoo_web.py (web mode) and validate.py.
"""

import os

FINAL = "final"
IN_PROGRESS = "in_progress"
NOT_STARTED = "not_started"

TIE = "TIE"

# Yahoo's scoreboard API status values.
API_STATUS = {"postevent": FINAL, "midevent": IN_PROGRESS, "preevent": NOT_STARTED}


def _starter_done(row) -> bool:
    """True if this starter's NFL game is over (or he had no game to play)."""
    status = (row.get("game_status") or "").strip().lower()
    if status.startswith("final") or "bye" in status:
        return True
    # Saved pages and older CSVs may have no game status: a score means he played.
    return status == "" and row.get("points") is not None


def matchup_status(player_rows) -> str:
    """final / in_progress / not_started for one matchup, from both teams' starters.

    Yahoo shows "Final W 34-10 vs Cle" next to a player once his game is over,
    and the kickoff time ("Sun 1:00 pm @ Car") with no points before it starts.
    """
    starters = [r for r in player_rows if r.get("was_starter")]
    if not starters:
        return NOT_STARTED
    if all(_starter_done(r) for r in starters):
        return FINAL
    if all(r.get("points") is None for r in starters):
        return NOT_STARTED
    return IN_PROGRESS


def winner(t1: dict, t2: dict, status: str = FINAL) -> str:
    """Name of the winning team, TIE for a real tie, or "" until the game is final."""
    if status != FINAL:
        return ""
    if t1["points"] > t2["points"]:
        return t1["name"]
    if t2["points"] > t1["points"]:
        return t2["name"]
    return TIE


# Bottle Drop: regular season weeks 1-14, playoffs weeks 15-17 (week 18 unused).
# Set YAHOO_PLAYOFF_START_WEEK (or --playoff-start-week) for another league; 0 means guess.
PLAYOFF_START_WEEK = int(os.getenv("YAHOO_PLAYOFF_START_WEEK", "15") or 0)


# Teams in the playoff bracket. 0 means guess from who played the first playoff week
# (playoffs.py), falling back to 6, Yahoo's default for a 12-team league.
PLAYOFF_TEAMS = int(os.getenv("YAHOO_PLAYOFF_TEAMS", "0") or 0)


def mark_playoffs(matchup_rows, start_week=None):
    """Set is_playoffs on every row: 1 from start_week on, 0 before it.

    With no start week (None or 0), only rows that don't have it yet are filled,
    by guessing: the regular season is every week where every team plays, and
    the first week where some don't (byes, eliminated teams) starts the playoffs.
    """
    week = lambda r: int(float(r["week"]))  # noqa: E731 - CSV rows hold strings
    if start_week:
        for r in matchup_rows:
            r["is_playoffs"] = 1 if week(r) >= start_week else 0
        return matchup_rows
    teams = {r[k] for r in matchup_rows for k in ("team1", "team2")}
    if not teams:
        return matchup_rows
    games = {}
    for r in matchup_rows:
        games[week(r)] = games.get(week(r), 0) + 1
    full = len(teams) // 2
    start = next((w for w in sorted(games) if games[w] < full), None)
    for r in matchup_rows:
        if r.get("is_playoffs") in (None, ""):
            r["is_playoffs"] = 1 if start is not None and week(r) >= start else 0
    return matchup_rows


def counts_toward_record(row) -> bool:
    """A final, regular-season matchup."""
    return row.get("status", FINAL) == FINAL and str(row.get("is_playoffs") or 0) not in ("1", "1.0")
