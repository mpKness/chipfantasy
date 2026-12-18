"""
Data check: looks for anything in the matchups and players CSVs that doesn't add up.

Reads only the CSVs (no Yahoo), so it's safe to run any time:

  python validate.py --matchups-csv yahoo_season_199661.csv \
                     --players-csv yahoo_season_199661_players.csv

Writes one row per problem found (yahoo_data_checks.csv by default):
  severity   error (the data is wrong), warning (worth a look), info (just so you know)
  check      short name of the check
  week, team where it was found, if it's about one week or team
  detail     what's wrong, in words

Checks:
  - every team plays exactly once in each regular-season week
  - unfinished weeks (pulled before or during the games) are flagged, not counted
  - real ties, 0-point teams and winners that don't match the scores
  - every team has the same number of counted games
  - each team's score equals the sum of its starters' points
  - starters per team match the usual lineup size; starters with no points
  - the same player twice in one week, players with no matchup and the reverse
  - a team's name changing during the season (team_key with two names)
"""

import argparse
import csv
import os
import sys
from collections import Counter, defaultdict

import records

FIELDS = ["severity", "check", "week", "team", "detail"]
SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}
TOLERANCE = 0.05


def _num(v):
    if v is None or str(v).strip() == "":
        return None
    try:
        return float(v)
    except ValueError:
        return None


def _week(v):
    n = _num(v)
    return int(n) if n is not None else None


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _status(m):
    """The matchup's status, guessing for CSVs written before the status column."""
    s = (m.get("status") or "").strip()
    if s:
        return s
    if _num(m.get("team1_points")) == 0 and _num(m.get("team2_points")) == 0:
        return records.NOT_STARTED
    return records.FINAL


def check(matchups, players=None, playoff_start_week=None):
    """Return a list of problem dicts (FIELDS).

    playoff_start_week (if given) decides which weeks are playoffs, over the file's is_playoffs.
    """
    out = []

    def add(severity, name, detail, week="", team=""):
        out.append({"severity": severity, "check": name, "week": week, "team": team,
                    "detail": detail})

    if not matchups:
        add("error", "no_matchups", "The matchups file has no rows.")
        return out

    if "status" not in matchups[0]:
        add("warning", "old_file",
            "This matchups file is from before the status column. Refresh to get it; "
            "0-0 games are treated as not played until then.")

    if playoff_start_week:
        records.mark_playoffs(matchups, playoff_start_week)
    elif "is_playoffs" not in matchups[0]:
        records.mark_playoffs(matchups)  # older file: guess from which weeks had byes
    for m in matchups:
        m["_week"] = _week(m.get("week"))
        m["_status"] = _status(m)
        m["_p1"], m["_p2"] = _num(m.get("team1_points")), _num(m.get("team2_points"))
        m["_playoffs"] = str(m.get("is_playoffs") or "0").strip() in ("1", "1.0")

    teams = sorted({m[k] for m in matchups for k in ("team1", "team2")})
    by_week = defaultdict(list)
    for m in matchups:
        by_week[m["_week"]].append(m)

    # ----- Who played whom -----
    for week in sorted(by_week):
        games = by_week[week]
        seen = Counter(t for m in games for t in (m["team1"], m["team2"]))
        for team, n in sorted(seen.items()):
            if n > 1:
                add("error", "team_twice", f"{team} is in {n} matchups this week.", week, team)
        playoffs = any(m["_playoffs"] for m in games)
        missing = [t for t in teams if t not in seen]
        if missing and not playoffs:
            for team in missing:
                add("error", "missing_team", f"{team} has no matchup in a regular-season week.",
                    week, team)
        for m in games:
            if m["team1"] == m["team2"]:
                add("error", "plays_itself", f"{m['team1']} is listed against itself.", week,
                    m["team1"])

    playoff_weeks = sorted({m["_week"] for m in matchups if m["_playoffs"]})
    if playoff_weeks:
        label = (f"Week {playoff_weeks[0]} is a playoff week" if len(playoff_weeks) == 1 else
                 f"Weeks {', '.join(map(str, playoff_weeks))} are playoff weeks")
        add("info", "playoffs", f"{label}, so it's left out of the regular-season standings."
            if len(playoff_weeks) == 1 else f"{label}, so they're left out of the regular-season standings.")

    # ----- Game status and winners -----
    for week in sorted(by_week):
        open_games = [m for m in by_week[week] if m["_status"] != records.FINAL]
        if open_games:
            kinds = sorted({m["_status"].replace("_", " ") for m in open_games})
            add("info", "not_final",
                f"{len(open_games)} of {len(by_week[week])} matchups aren't final yet "
                f"({', '.join(kinds)}). They're left out of records until a refresh after the games.",
                week)

    for m in matchups:
        week, s, p1, p2 = m["_week"], m["_status"], m["_p1"], m["_p2"]
        label = f"{m['team1']} {m.get('team1_points')} vs {m['team2']} {m.get('team2_points')}"
        if p1 is None or p2 is None:
            add("error", "missing_score", f"No score for one side: {label}.", week)
            continue
        if s != records.FINAL:
            if m.get("winner") == records.TIE and "status" not in m:
                continue  # old file, already reported once above
            if m.get("winner"):
                add("error", "early_winner", f"Has a winner but isn't final: {label}.", week)
            continue
        expected = records.winner({"name": m["team1"], "points": p1},
                                  {"name": m["team2"], "points": p2})
        if (m.get("winner") or "") != expected:
            add("error", "wrong_winner",
                f"Winner says '{m.get('winner')}' but the scores say '{expected}': {label}.", week)
        if expected == records.TIE:
            add("warning", "tie", f"A real tie, which is rare. Worth checking on Yahoo: {label}.",
                week)
        for team, pts in ((m["team1"], p1), (m["team2"], p2)):
            if pts == 0:
                add("warning", "zero_score", f"{team} scored 0 in a final game: {label}.", week, team)

    # ----- Records line up -----
    counted = [m for m in matchups if m["_status"] == records.FINAL and not m["_playoffs"]]
    games_per_team = Counter(t for m in counted for t in (m["team1"], m["team2"]))
    if games_per_team:
        usual = Counter(games_per_team.values()).most_common(1)[0][0]
        for team in teams:
            n = games_per_team.get(team, 0)
            if n != usual:
                add("error", "games_played",
                    f"{team} has {n} counted games; most teams have {usual}.", "", team)

    if players is not None:
        _check_players(matchups, players, add)

    if not any(p["severity"] in ("error", "warning") for p in out):
        add("info", "all_good", "No problems found.")
    weeks = sorted(w for w in by_week if w is not None)
    add("info", "summary",
        f"Checked {len(matchups)} matchups over {len(weeks)} weeks"
        + (f" and {len(players)} player rows" if players is not None else "")
        + f" for {len(teams)} teams.")
    out.sort(key=lambda p: (SEVERITY_ORDER.get(p["severity"], 9), p["check"],
                            p["week"] if isinstance(p["week"], int) else 0, p["team"]))
    return out


def _check_players(matchups, players, add):
    by_team_week = defaultdict(list)
    for r in players:
        by_team_week[(_week(r.get("week")), r.get("team_name"))].append(r)

    # Team names per team_key: a rename mid-season splits a team's record in two.
    names = defaultdict(set)
    for r in players:
        if r.get("team_key"):
            names[r["team_key"]].add(r.get("team_name"))
    for key, ns in sorted(names.items()):
        if len(ns) > 1:
            add("warning", "renamed_team",
                f"Team {key} shows up as {', '.join(sorted(ns))}. Records are kept by name, so "
                "they'll be split.", "", sorted(ns)[0])

    # Same player twice in one week.
    seen = Counter((_week(r.get("week")), r.get("player_key") or r.get("player_name")) for r in players)
    for (week, pk), n in sorted(seen.items(), key=lambda x: (x[0][0] or 0, str(x[0][1]))):
        if n > 1:
            who = next(r for r in players
                       if _week(r.get("week")) == week and (r.get("player_key") or r.get("player_name")) == pk)
            teams = sorted({r.get("team_name") for r in players
                            if _week(r.get("week")) == week
                            and (r.get("player_key") or r.get("player_name")) == pk})
            add("error", "player_twice",
                f"{who.get('player_name')} is listed {n} times ({', '.join(teams)}).", week)

    # Starter vs bench slot.
    for r in players:
        slot = (r.get("roster_slot") or "").upper()
        if str(r.get("was_starter")) == "1" and slot in ("BN", "IR", "IL"):
            add("error", "bench_starter",
                f"{r.get('player_name')} is marked as a starter but was in the {slot} slot.",
                _week(r.get("week")), r.get("team_name"))

    # Usual lineup size.
    starter_counts = {k: sum(str(r.get("was_starter")) == "1" for r in rows)
                      for k, rows in by_team_week.items()}
    usual = Counter(starter_counts.values()).most_common(1)[0][0] if starter_counts else None

    matchup_keys = set()
    for m in matchups:
        week = m["_week"]
        for me, opp, pts in (("team1", "team2", m["_p1"]), ("team2", "team1", m["_p2"])):
            team = m[me]
            matchup_keys.add((week, team))
            rows = by_team_week.get((week, team))
            if not rows:
                add("error", "no_players", "No player rows for this team's matchup.", week, team)
                continue
            starters = [r for r in rows if str(r.get("was_starter")) == "1"]
            if usual is not None and len(starters) != usual:
                add("warning", "lineup_size",
                    f"{len(starters)} starters; most lineups have {usual} (empty slot?).", week, team)
            wrong_opp = {r.get("opponent_name") for r in rows} - {m[opp]}
            if wrong_opp:
                add("error", "wrong_opponent",
                    f"Player rows say the opponent was {', '.join(sorted(map(str, wrong_opp)))}, "
                    f"the matchup says {m[opp]}.", week, team)
            if m["_status"] != records.FINAL:
                continue
            blank = [r for r in starters if _num(r.get("points")) is None
                     and "bye" not in (r.get("game_status") or "").lower()]
            for r in blank:
                add("warning", "starter_no_points",
                    f"{r.get('player_name')} started in a final game but has no points.", week, team)
            total = sum(_num(r.get("points")) or 0 for r in starters)
            if pts is not None and abs(total - pts) > TOLERANCE:
                add("error", "score_mismatch",
                    f"Team score is {pts:g} but its starters add up to {total:.2f}.", week, team)

    for (week, team) in sorted(by_team_week, key=lambda k: (k[0] or 0, str(k[1]))):
        if (week, team) not in matchup_keys:
            add("error", "no_matchup", "Player rows for a team with no matchup that week.", week, team)


def write_checks_csv(problems, out_path):
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for p in problems:
            w.writerow(p)


def print_report(problems):
    counts = Counter(p["severity"] for p in problems)
    print(f"Data check: {counts.get('error', 0)} errors, {counts.get('warning', 0)} warnings, "
          f"{counts.get('info', 0)} notes")
    for p in problems:
        where = " ".join(x for x in (f"week {p['week']}" if p["week"] != "" else "", p["team"]) if x)
        print(f"  [{p['severity']}] {p['check']}{' (' + where + ')' if where else ''}: {p['detail']}")


def main():
    league_id = os.getenv("YAHOO_LEAGUE_ID", "199661")
    ap = argparse.ArgumentParser(description="Check the matchups and players CSVs for anything that doesn't add up")
    ap.add_argument("--league-id", default=league_id,
                    help=f"League ID, used for the default file names (default {league_id})")
    ap.add_argument("--matchups-csv", default=None,
                    help="Matchups CSV (default yahoo_season_<league>.csv)")
    ap.add_argument("--players-csv", default=None,
                    help="Players CSV (default yahoo_season_<league>_players.csv; skipped if missing)")
    ap.add_argument("--checks-out", default="yahoo_data_checks.csv", help="Where to write the problems found")
    ap.add_argument("--playoff-start-week", type=int, default=records.PLAYOFF_START_WEEK,
                    help=f"First playoff week (default {records.PLAYOFF_START_WEEK or 'from the file'}, "
                         "or YAHOO_PLAYOFF_START_WEEK; 0 = use the file's is_playoffs column)")
    ap.add_argument("--strict", action="store_true", help="Exit with code 1 if there are any errors")
    args = ap.parse_args()

    matchups_csv = args.matchups_csv or f"yahoo_season_{args.league_id}.csv"
    players_csv = args.players_csv or f"yahoo_season_{args.league_id}_players.csv"
    if not os.path.exists(matchups_csv):
        raise SystemExit(f"Error: no matchups file at {matchups_csv}. Run main.py --season first.")
    matchups = read_csv(matchups_csv)
    players = read_csv(players_csv) if os.path.exists(players_csv) else None
    if players is None:
        print(f"No players file at {players_csv}; checking matchups only.")

    problems = check(matchups, players, args.playoff_start_week)
    write_checks_csv(problems, args.checks_out)
    print_report(problems)
    print(f"Wrote {len(problems)} rows to {args.checks_out}")
    if args.strict and any(p["severity"] == "error" for p in problems):
        sys.exit(1)


if __name__ == "__main__":
    main()
