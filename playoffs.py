"""
Playoff bracket and "what if" seeding from the CSVs the other scripts wrote. No Yahoo page loads.

    python playoffs.py
    python playoffs.py --matchups-csv yahoo_season_199661.csv --luck-csv yahoo_season_199661_luck.csv

Writes:

  yahoo_season_<league>_bracket.csv  one row per playoff-week game (and first-round
                                     bye): round, seeds, scores, winner. Before the
                                     playoffs start it holds the first round as it
                                     stands now (status "projected").
  yahoo_season_<league>_whatif.csv   one row per team: its real seed and how far it
                                     got, then its seed under other ways of ranking
                                     the regular season, and who got robbed.

Seeds: regular-season record (ties count half). Teams with the same record are
split by their head-to-head record against each other, then points for
(Bottle Drop's rule; --tiebreak points skips head-to-head). Only final
regular-season games count (records.py).

Bracket: the top --playoff-teams seeds. The script doesn't assume a format; it
follows the games Yahoo scheduled. Each playoff week, a game between two teams
still alive is a bracket game, its loser is out, and an alive team with no game
had a bye. Games between eliminated playoff teams are placement games (3rd place,
5th place), and games between teams that missed the playoffs are consolation.
A tie in a playoff game sends the higher seed through.

What-if seeding needs the luck CSV from insights.py (run it first). Each scenario
ranks the 12 teams a different way and takes the top --playoff-teams:

  all_play     expected wins from playing every team every week
  best_lineup  wins if the team had started its best possible lineup each week
  both_best    wins if both teams had started their best lineups
  schedule     average wins over all 12 teams' schedules
  points       points for alone

Verdict: "Earned it" made the playoffs and was in under all 5 scenarios,
"Lucky" made it but was out under 3 or more, "Robbed" missed but was in under
3 or more, "Fair" missed and was out under all 5, otherwise "Bubble".
"""

import argparse
import csv
import os
import sys
from collections import defaultdict

import records

LEAGUE_ID_DEFAULT = os.getenv("YAHOO_LEAGUE_ID", "199661")

BRACKET_FIELDS = [
    "week", "round", "bracket", "team1", "team1_seed", "team1_points",
    "team2", "team2_seed", "team2_points", "winner", "loser", "margin", "status",
]
SCENARIOS = [
    ("all_play", "All-play"),
    ("best_lineup", "Best lineup"),
    ("both_best", "Both best lineups"),
    ("schedule", "Average schedule"),
    ("points", "Points for"),
]
WHATIF_FIELDS = [
    "team_name", "seed", "wins", "losses", "ties", "points", "made_playoffs", "playoff_result",
    *[f for key, _ in SCENARIOS for f in (f"{key}_value", f"{key}_seed", f"{key}_in")],
    "scenarios_in", "best_seed", "worst_seed", "verdict", "note",
]


def _f(x):
    if x is None or x == "":
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _week(r):
    return int(float(r["week"]))


def _is_playoffs(r):
    return str(r.get("is_playoffs") or "0").strip() in ("1", "1.0", "True", "true")


def _status(r):
    return (r.get("status") or records.FINAL).strip().lower() or records.FINAL


# --------------------------------------------------------------------------
# Seeds
# --------------------------------------------------------------------------

def standings(matchups, tiebreak="h2h"):
    """[{team_name, wins, losses, ties, points, seed}] from final regular-season games, best first.

    Teams with the same record are split by their head-to-head record against
    each other (tiebreak="h2h"), then points for; tiebreak="points" skips head-to-head."""
    teams = {}
    h2h = defaultdict(float)  # (team, opponent) -> wins over that opponent, ties count half
    for m in matchups:
        for k in ("team1", "team2"):
            teams.setdefault(m[k], {"team_name": m[k], "wins": 0, "losses": 0, "ties": 0, "points": 0.0})
        if not records.counts_toward_record(m):
            continue
        p1, p2 = _f(m.get("team1_points")), _f(m.get("team2_points"))
        if p1 is None or p2 is None:
            continue
        t1, t2 = m["team1"], m["team2"]
        a, b = teams[t1], teams[t2]
        a["points"] += p1
        b["points"] += p2
        h2h[(t1, t2)] += 0  # mark the pair as having played
        h2h[(t2, t1)] += 0
        if p1 > p2:
            a["wins"] += 1
            b["losses"] += 1
            h2h[(t1, t2)] += 1
        elif p2 > p1:
            b["wins"] += 1
            a["losses"] += 1
            h2h[(t2, t1)] += 1
        else:
            a["ties"] += 1
            b["ties"] += 1
            h2h[(t1, t2)] += 0.5
            h2h[(t2, t1)] += 0.5

    def pct(t):
        games = t["wins"] + t["losses"] + t["ties"]
        return (t["wins"] + t["ties"] / 2) / games if games else 0.0

    groups = defaultdict(list)
    for t in teams.values():
        groups[round(pct(t), 6)].append(t)
    rows = []
    for _p, group in sorted(groups.items(), key=lambda kv: -kv[0]):
        names = {t["team_name"] for t in group}
        for t in group:
            # Share of the games against the other tied teams that this team won.
            won = sum(h2h.get((t["team_name"], o), 0) for o in names - {t["team_name"]})
            played = sum(h2h.get((t["team_name"], o), 0) + h2h.get((o, t["team_name"]), 0)
                         for o in names - {t["team_name"]})
            t["h2h"] = won / played if played and tiebreak == "h2h" and len(group) > 1 else 0.0
        rows += sorted(group, key=lambda t: (-t["h2h"], -t["points"], t["team_name"]))
    for i, t in enumerate(rows, 1):
        t["seed"] = i
        t["points"] = round(t["points"], 2)
        del t["h2h"]
    return rows


def first_round(n_playoff):
    """[(high seed, low seed or None for a bye)] for a standard bracket of n_playoff teams."""
    size = 1
    while size < n_playoff:
        size *= 2
    out = []
    for s in range(1, size // 2 + 1):
        other = size + 1 - s
        out.append((s, other if other <= n_playoff else None))
    return out


def guess_playoff_teams(seeds, playoff_games, default=6):
    """How many teams made the playoffs, from who played in the first playoff week.

    Tries every even field size and keeps the ones where the top seeds that should
    have byes sat out and every other playoff team played another playoff team.
    Falls back to default when nothing (or more than one size besides it) fits."""
    if not playoff_games:
        return default
    first = min(_week(g) for g in playoff_games)
    opp = {}
    for g in playoff_games:
        if _week(g) == first:
            opp[g["team1"]], opp[g["team2"]] = g["team2"], g["team1"]
    seed_of = {t["team_name"]: t["seed"] for t in seeds}
    fits = []
    for n in range(2, len(seeds) + 1, 2):
        ok = True
        for hi, lo in first_round(n):
            team = seeds[hi - 1]["team_name"]
            if lo is None:
                ok &= team not in opp
            else:
                o = opp.get(team)
                ok &= o is not None and seed_of.get(o, 99) <= n
        if ok:
            fits.append(n)
    if default in fits or not fits:
        return default
    return fits[-1] if len(fits) == 1 else default


# --------------------------------------------------------------------------
# Bracket
# --------------------------------------------------------------------------

def _round_name(alive):
    return {2: "Championship", 3: "Semifinal", 4: "Semifinal"}.get(alive, "Quarterfinal" if alive <= 8 else f"Round of {alive}")


def bracket(matchups, seeds, n_playoff):
    """(bracket rows, {team: playoff result}) following the playoff-week games."""
    seed_of = {t["team_name"]: t["seed"] for t in seeds}
    by_seed = {t["seed"]: t["team_name"] for t in seeds}
    playoff_teams = {by_seed[s] for s in range(1, n_playoff + 1) if s in by_seed}
    games = sorted((m for m in matchups if _is_playoffs(m)), key=lambda m: (_week(m), int(float(m.get("matchup_index") or 0))))
    result = {t["team_name"]: ("Missed playoffs" if t["team_name"] not in playoff_teams else "") for t in seeds}

    rows = []

    def row(week, rnd, kind, t1, p1, t2, p2, status, winner=""):
        # Higher seed first.
        if t2 and seed_of.get(t2, 99) < seed_of.get(t1, 99):
            t1, p1, t2, p2 = t2, p2, t1, p1
        loser = ""
        if winner:
            loser = t2 if winner == t1 else t1
        margin = round(abs(p1 - p2), 2) if p1 is not None and p2 is not None and status == records.FINAL else None
        rows.append({
            "week": week, "round": rnd, "bracket": kind,
            "team1": t1, "team1_seed": seed_of.get(t1), "team1_points": p1,
            "team2": t2 or "", "team2_seed": seed_of.get(t2) if t2 else None, "team2_points": p2,
            "winner": winner, "loser": loser, "margin": margin, "status": status,
        })

    if not games:
        # Not started: the first round as it stands.
        for hi, lo in first_round(n_playoff):
            t1 = by_seed.get(hi)
            if not t1:
                continue
            if lo is None:
                row("", "Bye", "playoffs", t1, None, "", None, "projected", winner=t1)
            elif lo in by_seed:
                row("", _round_name(n_playoff), "playoffs", t1, None, by_seed[lo], None, "projected")
        return rows, result

    alive = set(playoff_teams)
    out_in = {}  # eliminated team -> round it lost in
    for week in sorted({_week(g) for g in games}):
        wk = [g for g in games if _week(g) == week]
        playing = {g[k] for g in wk for k in ("team1", "team2")}
        rnd = _round_name(len(alive))
        losers = set()
        for g in wk:
            t1, t2 = g["team1"], g["team2"]
            p1, p2 = _f(g.get("team1_points")), _f(g.get("team2_points"))
            status = _status(g)
            winner = ""
            if status == records.FINAL and p1 is not None and p2 is not None:
                if p1 != p2:
                    winner = t1 if p1 > p2 else t2
                else:  # tie: higher seed goes through
                    winner = t1 if seed_of.get(t1, 99) < seed_of.get(t2, 99) else t2
            if t1 in alive and t2 in alive:
                row(week, rnd, "playoffs", t1, p1, t2, p2, status, winner)
                if winner:
                    losers.add(t2 if winner == t1 else t1)
                    out_in[t2 if winner == t1 else t1] = rnd
            elif t1 in playoff_teams and t2 in playoff_teams:
                r1, r2 = out_in.get(t1), out_in.get(t2)
                name = ("3rd place" if r1 == r2 == "Semifinal" else
                        "5th place" if r1 == r2 == "Quarterfinal" else "Placement")
                row(week, name, "placement", t1, p1, t2, p2, status, winner)
                if winner and name in ("3rd place", "5th place"):
                    place = 3 if name == "3rd place" else 5
                    result[winner] = _ordinal(place)
                    result[t2 if winner == t1 else t1] = _ordinal(place + 1)
            elif t1 not in playoff_teams and t2 not in playoff_teams:
                row(week, "Consolation", "consolation", t1, p1, t2, p2, status, winner)
            else:
                # A playoff team against a non-playoff team: the field size is off.
                row(week, "Playoffs?", "unknown", t1, p1, t2, p2, status, winner)
        for t in sorted(alive - playing, key=lambda t: seed_of.get(t, 99)):
            if len(alive) > 1:
                row(week, "Bye", "playoffs", t, None, "", None, records.FINAL, winner=t)
        final = rnd == "Championship" and all(_status(g) == records.FINAL for g in wk if g["team1"] in alive)
        for t in losers:
            if not result.get(t):
                result[t] = "Runner-up" if final else f"Lost in {rnd.lower()}"
        alive -= losers
        if final and len(alive) == 1:
            result[next(iter(alive))] = "Champion"
    for t in alive:
        if not result.get(t):
            result[t] = "Still alive"
    return rows, result


def _ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


# --------------------------------------------------------------------------
# What if
# --------------------------------------------------------------------------

def _scenario_values(luck_row, team):
    """{scenario: value} for one team; higher is better."""
    if luck_row is None:
        return {"points": team["points"]}

    def wins(prefix):
        w, t = _f(luck_row.get(f"{prefix}wins")), _f(luck_row.get(f"{prefix}ties")) or 0
        return None if w is None else w + t / 2

    return {
        "all_play": _f(luck_row.get("expected_wins")),
        "best_lineup": wins("best_lineup_"),
        "both_best": wins("both_best_"),
        "schedule": _f(luck_row.get("schedule_avg_wins")),
        "points": team["points"],
    }


def whatif(seeds, results, n_playoff, luck=None):
    luck_by = {r["team_name"]: r for r in (luck or [])}
    rows = []
    for t in seeds:
        rows.append({
            "team_name": t["team_name"], "seed": t["seed"],
            "wins": t["wins"], "losses": t["losses"], "ties": t["ties"], "points": t["points"],
            "made_playoffs": int(t["seed"] <= n_playoff),
            "playoff_result": results.get(t["team_name"], ""),
            "_values": _scenario_values(luck_by.get(t["team_name"]) if luck else None, t),
        })
    for key, _label in SCENARIOS:
        have = [r for r in rows if r["_values"].get(key) is not None]
        # Ties in the scenario value fall back to points for, like the real standings.
        have.sort(key=lambda r: (-r["_values"][key], -r["points"], r["team_name"]))
        for i, r in enumerate(have, 1):
            r[f"{key}_value"] = round(r["_values"][key], 2)
            r[f"{key}_seed"] = i
            r[f"{key}_in"] = int(i <= n_playoff)
    for r in rows:
        ins = [r[f"{k}_in"] for k, _ in SCENARIOS if f"{k}_in" in r]
        seeds_ = [r[f"{k}_seed"] for k, _ in SCENARIOS if f"{k}_seed" in r]
        r["scenarios_in"] = sum(ins)
        r["best_seed"] = min(seeds_) if seeds_ else None
        r["worst_seed"] = max(seeds_) if seeds_ else None
        n = len(ins)
        if not n:
            r["verdict"], r["note"] = "", ""
        else:
            r["verdict"], r["note"] = _verdict(r, n, n_playoff)
        del r["_values"]
    return rows


def _verdict(r, n, n_playoff):
    """(verdict, note). k = how many of the n other rankings had the team in."""
    k = r["scenarios_in"]
    seed = _ordinal(r["seed"])
    if r["made_playoffs"]:
        if k == n:
            return "Earned it", f"Made the playoffs as the {seed} seed and would have under every other ranking."
        if k * 2 < n:
            return "Lucky", (f"Got in as the {seed} seed but would have missed under {n - k} of {n} other rankings "
                             f"(as low as {_ordinal(r['worst_seed'])}).")
        return "Bubble", f"Got in as the {seed} seed; out under {n - k} of {n} other rankings."
    if k * 2 > n:
        return "Robbed", (f"Missed as the {seed} seed but would have made it under {k} of {n} other rankings "
                          f"(as high as {_ordinal(r['best_seed'])}).")
    if k == 0:
        return "Fair", f"Missed as the {seed} seed and would have missed under every other ranking too."
    return "Bubble", f"Missed as the {seed} seed; in under {k} of {n} other rankings."


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def build(matchups, luck=None, playoff_teams=0, playoff_start_week=None, tiebreak="h2h"):
    matchups = [dict(m) for m in matchups]
    if playoff_start_week:
        records.mark_playoffs(matchups, playoff_start_week)
    elif matchups and "is_playoffs" not in matchups[0]:
        records.mark_playoffs(matchups)
    seeds = standings(matchups, tiebreak)
    playoff_games = [m for m in matchups if _is_playoffs(m)]
    n = playoff_teams or guess_playoff_teams(seeds, playoff_games)
    n = min(n, len(seeds))
    games, results = bracket(matchups, seeds, n)
    return games, whatif(seeds, results, n, luck), n


def write_csv(rows, fields, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Playoff bracket and what-if seeding from the season CSVs (no Yahoo calls)")
    ap.add_argument("--league-id", default=LEAGUE_ID_DEFAULT)
    ap.add_argument("--matchups-csv", default=None, help="Season matchups CSV (default yahoo_season_<league>.csv)")
    ap.add_argument("--luck-csv", default=None,
                    help="insights.py luck CSV for the what-if rankings (default yahoo_season_<league>_luck.csv if it exists)")
    ap.add_argument("--playoff-teams", type=int, default=records.PLAYOFF_TEAMS,
                    help=f"Teams in the playoff bracket (default {records.PLAYOFF_TEAMS or 'guessed'}, "
                         "or YAHOO_PLAYOFF_TEAMS; 0 = guess from the first playoff week, else 6)")
    ap.add_argument("--playoff-start-week", type=int, default=records.PLAYOFF_START_WEEK,
                    help=f"First playoff week (default {records.PLAYOFF_START_WEEK or 'from the file'}; "
                         "0 = use the file's is_playoffs column)")
    ap.add_argument("--tiebreak", choices=["h2h", "points"], default="h2h",
                    help="How teams with the same record are seeded: head-to-head record between them, "
                         "then points for (h2h, Bottle Drop's rule), or points for alone")
    ap.add_argument("--bracket-out", default=None)
    ap.add_argument("--whatif-out", default=None)
    args = ap.parse_args(argv)

    base = f"yahoo_season_{args.league_id}"
    matchups_csv = args.matchups_csv or f"{base}.csv"
    if not os.path.exists(matchups_csv):
        raise SystemExit(f"Error: {matchups_csv} not found. Run python main.py --season --source web first.")
    luck_csv = args.luck_csv or f"{base}_luck.csv"
    luck = read_csv(luck_csv) if os.path.exists(luck_csv) else None
    if luck is None:
        print(f"No {luck_csv}: the what-if seeding only ranks by points. Run python insights.py first for the rest.")

    games, teams, n = build(read_csv(matchups_csv), luck, args.playoff_teams, args.playoff_start_week, args.tiebreak)
    if not teams:
        raise SystemExit("Error: no teams in that matchups CSV.")
    print(f"{n} playoff teams.")
    champ = next((t["team_name"] for t in teams if t["playoff_result"] == "Champion"), "")
    if champ:
        print(f"Champion: {champ}")
    for t in teams:
        if t["verdict"] in ("Robbed", "Lucky"):
            print(f"  {t['verdict']}: {t['team_name']}. {t['note']}")
    for rows, fields, path in ((games, BRACKET_FIELDS, args.bracket_out or f"{base}_bracket.csv"),
                               (teams, WHATIF_FIELDS, args.whatif_out or f"{base}_whatif.csv")):
        write_csv(rows, fields, path)
        print(f"Wrote {len(rows)} rows to {path}")


if __name__ == "__main__":
    sys.exit(main())
