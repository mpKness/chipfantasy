"""
Luck and lineup insights from the CSVs main.py already wrote. No Yahoo page loads.

    python insights.py
    python insights.py --matchups-csv yahoo_season_199661.csv --players-csv yahoo_season_199661_players.csv

Reads the season matchups CSV and players CSV and writes:

  yahoo_season_<league>_luck.csv       one row per team: real record vs all-play
                                       record, schedule luck, close games,
                                       consistency, and lineup efficiency
  yahoo_season_<league>_lineups.csv    one row per team per week: points vs the
                                       best lineup the roster allowed, the worst
                                       start/sit call, all-play record that week
  yahoo_season_<league>_schedules.csv  every team's record against every other
                                       team's schedule
  yahoo_season_<league>_positions.csv  started points per week at each position
                                       vs the league average

Only weeks that are over count (every game final or a bye).

All-play: a team's score each week against all 11 other scores. Expected wins
= the share of teams it outscored, summed over weeks. Luck = actual wins minus
expected wins (ties count half).

Schedule luck: team A's record if it had played team B's opponents, for every B
(when B's opponent was A, A plays B instead). Schedule luck = actual wins minus
the average over all 12 schedules.

Best lineup: the most points the team's roster (starters + bench, not IR) could
have scored that week, filling the same lineup slots the league uses with each
player's primary position.
"""

import argparse
import csv
import os
import statistics
import sys
from collections import defaultdict

LEAGUE_ID_DEFAULT = os.getenv("YAHOO_LEAGUE_ID", "199661")
CLOSE_GAME = 10.0
BENCH_SLOTS = {"BN", ""}
IR_SLOTS = {"IR", "IL", "IR+", "NA"}
# Which positions each flex slot takes. Anything else only takes its own position.
FLEX_SLOTS = {
    "W/R/T": ("WR", "RB", "TE"),
    "W/R": ("WR", "RB"),
    "W/T": ("WR", "TE"),
    "R/T": ("RB", "TE"),
    "Q/W/R/T": ("QB", "WR", "RB", "TE"),
    "OP": ("QB", "WR", "RB", "TE"),
}
SLOT_ALIASES = {"D": "DEF", "DST": "DEF", "D/ST": "DEF", "PK": "K"}
POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"]

LUCK_FIELDS = [
    "rank", "team_name", "weeks", "wins", "losses", "ties",
    "all_play_wins", "all_play_losses", "all_play_ties", "all_play_pct",
    "expected_wins", "luck", "schedule_avg_wins", "schedule_luck",
    "best_schedule", "worst_schedule",
    "close_wins", "close_losses", "blowout_wins", "blowout_losses",
    "high_score_weeks", "low_score_weeks", "avg_points", "points_stdev",
    "points", "optimal_points", "bench_points_lost", "lineup_efficiency",
    "perfect_lineups", "losses_lineup_cost", "worst_call",
    "best_lineup_wins", "best_lineup_losses", "best_lineup_ties", "wins_left_on_bench",
    "both_best_wins", "both_best_losses", "both_best_ties", "worst_manager_rank",
]
LINEUP_FIELDS = [
    "week", "team_name", "opponent_name", "points", "opponent_points", "result",
    "optimal_points", "points_left", "lineup_efficiency", "lost_to_lineup",
    "all_play_wins", "all_play_losses", "week_rank",
    "worst_call", "worst_call_points", "benched_player", "benched_points",
    "started_player", "started_points", "slot",
    "best_lineup_points", "best_lineup_result", "opponent_optimal", "both_best_result",
]
SCHEDULE_FIELDS = ["team_name", "schedule_of", "wins", "losses", "ties", "actual"]
POSITION_FIELDS = ["team_name", "position", "starts", "points", "points_per_week",
                   "league_avg_per_week", "vs_league", "rank"]


def _f(x):
    if x is None or x == "":
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _week(x):
    return int(float(x))


def _pos(r):
    p = (r.get("primary_pos") or "").split(",")[0].strip().upper()
    return SLOT_ALIASES.get(p, p)


def _slot(r):
    s = (r.get("roster_slot") or "").strip().upper()
    return SLOT_ALIASES.get(s, s)


def _starter(r):
    v = str(r.get("was_starter", "")).strip()
    if v in ("1", "True", "true"):
        return True
    if v in ("0", "False", "false"):
        return False
    return _slot(r) not in BENCH_SLOTS | IR_SLOTS


def _wins(w, t):
    return w + t / 2


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------

def finished_weeks(players):
    """Weeks where some player scored and no game is still to be played."""
    scored, pending = set(), set()
    for r in players:
        w = _week(r["week"])
        if _f(r.get("points")):
            scored.add(w)
        status = str(r.get("game_status") or "").strip().lower()
        if status and not status.startswith(("final", "bye")):
            pending.add(w)
    return scored - pending


def load_games(matchups, weeks=None):
    """[(week, team1, pts1, team2, pts2)] for weeks with scores."""
    games = []
    for m in matchups:
        w = _week(m["week"])
        p1, p2 = _f(m.get("team1_points")), _f(m.get("team2_points"))
        if p1 is None or p2 is None or (weeks is not None and w not in weeks):
            continue
        games.append((w, m["team1"], p1, m["team2"], p2))
    return games


def lineup_template(players):
    """The league's starting slots, e.g. {"QB": 1, "WR": 2, ...}: the most
    common set of starter slots across all team-weeks."""
    counts = defaultdict(lambda: defaultdict(int))
    for r in players:
        if _starter(r):
            counts[(_week(r["week"]), r["team_name"])][_slot(r)] += 1
    shapes = defaultdict(int)
    for c in counts.values():
        shapes[tuple(sorted(c.items()))] += 1
    if not shapes:
        return {}
    return dict(max(shapes.items(), key=lambda kv: (kv[1], sum(n for _, n in kv[0])))[0])


# --------------------------------------------------------------------------
# Lineups
# --------------------------------------------------------------------------

def best_lineup(pool, template):
    """
    pool: [{"name", "pos", "points"}]. Returns (total, {slot: [players]}).
    Fills single-position slots with the best players at each position, then
    flex slots (narrowest first) with the best players left.
    """
    left = sorted(pool, key=lambda p: -p["points"])
    used = set()
    filled = defaultdict(list)
    fixed = [(s, n) for s, n in template.items() if s not in FLEX_SLOTS]
    flex = sorted(((s, n) for s, n in template.items() if s in FLEX_SLOTS),
                  key=lambda sn: len(FLEX_SLOTS[sn[0]]))
    for slot, n in fixed + flex:
        ok = FLEX_SLOTS.get(slot, (slot,))
        for i, p in enumerate(left):
            if len(filled[slot]) >= n:
                break
            if i not in used and p["pos"] in ok:
                used.add(i)
                filled[slot].append(p)
    total = sum(p["points"] for ps in filled.values() for p in ps)
    return round(total, 2), dict(filled)


def worst_call(starters, bench, template):
    """The benched player who most outscored a starter he could have replaced.
    Returns (gap, benched, started, slot) or None."""
    best = None
    for s in starters:
        ok = FLEX_SLOTS.get(s["slot"], (s["slot"],))
        for b in bench:
            if b["pos"] not in ok:
                continue
            gap = b["points"] - s["points"]
            if gap > 0 and (best is None or gap > best[0]):
                best = (round(gap, 2), b, s, s["slot"])
    return best


def lineup_weeks(players, games, template):
    """One dict per team-week (see LINEUP_FIELDS)."""
    weeks = {w for w, *_ in games}
    roster = defaultdict(list)
    for r in players:
        w = _week(r["week"])
        if w not in weeks:
            continue
        slot = _slot(r)
        if slot in IR_SLOTS:
            continue
        roster[(w, r["team_name"])].append({
            "name": r.get("player_name", ""),
            "pos": _pos(r),
            "slot": slot,
            "starter": _starter(r),
            "points": _f(r.get("points")) or 0.0,
        })

    scores = defaultdict(dict)  # week -> team -> (points, opponent, opp points)
    for w, t1, p1, t2, p2 in games:
        scores[w][t1] = (p1, t2, p2)
        scores[w][t2] = (p2, t1, p1)

    out = []
    for w in sorted(scores):
        week_scores = sorted((s[0] for s in scores[w].values()), reverse=True)
        for team, (pts, opp, opp_pts) in sorted(scores[w].items()):
            pool = roster.get((w, team), [])
            starters = [p for p in pool if p["starter"]]
            bench = [p for p in pool if not p["starter"]]
            started = round(sum(p["points"] for p in starters), 2)
            optimal, _ = best_lineup(pool, template) if pool else (started, {})
            optimal = max(optimal, started)  # never "better" than what was started
            others = [s for t, s in scores[w].items() if t != team]
            ap_w = sum(pts > o[0] for o in others)
            ap_l = sum(pts < o[0] for o in others)
            result = "W" if pts > opp_pts else "L" if pts < opp_pts else "T"
            # Swap in the extra points the best lineup would have scored.
            better = pts + (optimal - started)
            call = worst_call(starters, bench, template)
            row = {
                "week": w, "team_name": team, "opponent_name": opp,
                "points": round(pts, 2), "opponent_points": round(opp_pts, 2), "result": result,
                "optimal_points": round(optimal, 2),
                "points_left": round(optimal - started, 2),
                "lineup_efficiency": round(100 * started / optimal, 1) if optimal > 0 else None,
                "lost_to_lineup": int(result != "W" and better > opp_pts),
                "all_play_wins": ap_w, "all_play_losses": ap_l,
                "week_rank": week_scores.index(pts) + 1,
                "worst_call": "", "worst_call_points": None,
                "benched_player": "", "benched_points": None,
                "started_player": "", "started_points": None, "slot": "",
                # The real score with the best lineup's extra points, vs their real score.
                "best_lineup_points": round(better, 2),
                "best_lineup_result": _result(better, opp_pts),
            }
            if call:
                gap, b, s, slot = call
                row.update({
                    "worst_call": f"Started {s['name']} ({s['points']:g}) over {b['name']} ({b['points']:g})",
                    "worst_call_points": gap,
                    "benched_player": b["name"], "benched_points": round(b["points"], 2),
                    "started_player": s["name"], "started_points": round(s["points"], 2),
                    "slot": slot,
                })
            out.append(row)
    # Second pass: needs every team's best lineup for the week.
    best = {(r["week"], r["team_name"]): r["best_lineup_points"] for r in out}
    for r in out:
        opp_best = best[(r["week"], r["opponent_name"])]
        r["opponent_optimal"] = round(opp_best, 2)
        r["both_best_result"] = _result(r["best_lineup_points"], opp_best)
    return out


def _result(mine, theirs):
    return "W" if mine > theirs + 0.005 else "L" if mine < theirs - 0.005 else "T"


# --------------------------------------------------------------------------
# Schedules
# --------------------------------------------------------------------------

def schedule_records(games):
    """{(team, schedule_of): (w, l, t)} for every pair of teams."""
    score = defaultdict(dict)   # week -> team -> points
    opp = defaultdict(dict)     # week -> team -> opponent
    for w, t1, p1, t2, p2 in games:
        score[w][t1], score[w][t2] = p1, p2
        opp[w][t1], opp[w][t2] = t2, t1
    teams = sorted({t for w in score for t in score[w]})
    out = {}
    for a in teams:
        for b in teams:
            w_ = l_ = t_ = 0
            for wk in score:
                if a not in score[wk] or b not in opp[wk]:
                    continue
                o = opp[wk][b]
                if o == a:
                    o = b
                mine, theirs = score[wk][a], score[wk][o]
                if mine > theirs:
                    w_ += 1
                elif mine < theirs:
                    l_ += 1
                else:
                    t_ += 1
            out[(a, b)] = (w_, l_, t_)
    return out


def _record(wlt):
    w, l, t = wlt
    return f"{w}-{l}" + (f"-{t}" if t else "")


# --------------------------------------------------------------------------
# Team summary
# --------------------------------------------------------------------------

def summarize(games, lineups, schedules):
    teams = sorted({r["team_name"] for r in lineups})
    by_team = defaultdict(list)
    for r in lineups:
        by_team[r["team_name"]].append(r)
    week_hi, week_lo = {}, {}
    for r in lineups:
        w = r["week"]
        week_hi[w] = max(week_hi.get(w, r["points"]), r["points"])
        week_lo[w] = min(week_lo.get(w, r["points"]), r["points"])

    out = []
    n_teams = len(teams)
    for team in teams:
        rows = by_team[team]
        wins = sum(r["result"] == "W" for r in rows)
        losses = sum(r["result"] == "L" for r in rows)
        ties = sum(r["result"] == "T" for r in rows)
        apw = sum(r["all_play_wins"] for r in rows)
        apl = sum(r["all_play_losses"] for r in rows)
        apt = len(rows) * (n_teams - 1) - apw - apl
        expected = sum((r["all_play_wins"] + (n_teams - 1 - r["all_play_wins"] - r["all_play_losses"]) / 2)
                       / max(1, n_teams - 1) for r in rows)
        sched = {b: schedules[(team, b)] for b in teams}
        sched_wins = [_wins(w, t) for w, _l, t in sched.values()]
        others = {b: v for b, v in sched.items() if b != team}
        best = max(others.items(), key=lambda kv: _wins(kv[1][0], kv[1][2]), default=None)
        worst = min(others.items(), key=lambda kv: _wins(kv[1][0], kv[1][2]), default=None)
        margins = [r["points"] - r["opponent_points"] for r in rows]
        pts = [r["points"] for r in rows]
        optimal = sum(r["optimal_points"] for r in rows)
        bench_lost = sum(r["points_left"] for r in rows)
        calls = [r for r in rows if r["worst_call_points"]]
        worst_call_row = max(calls, key=lambda r: r["worst_call_points"], default=None)
        out.append({
            "team_name": team,
            "weeks": len(rows),
            "wins": wins, "losses": losses, "ties": ties,
            "all_play_wins": apw, "all_play_losses": apl, "all_play_ties": apt,
            "all_play_pct": round(100 * (apw + apt / 2) / max(1, apw + apl + apt), 1),
            "expected_wins": round(expected, 2),
            "luck": round(_wins(wins, ties) - expected, 2),
            "schedule_avg_wins": round(statistics.mean(sched_wins), 2) if sched_wins else None,
            "schedule_luck": round(_wins(wins, ties) - statistics.mean(sched_wins), 2) if sched_wins else None,
            "best_schedule": f"{best[0]} ({_record(best[1])})" if best else "",
            "worst_schedule": f"{worst[0]} ({_record(worst[1])})" if worst else "",
            "close_wins": sum(0 < m < CLOSE_GAME for m in margins),
            "close_losses": sum(-CLOSE_GAME < m < 0 for m in margins),
            "blowout_wins": sum(m >= 3 * CLOSE_GAME for m in margins),
            "blowout_losses": sum(m <= -3 * CLOSE_GAME for m in margins),
            "high_score_weeks": sum(r["points"] == week_hi[r["week"]] for r in rows),
            "low_score_weeks": sum(r["points"] == week_lo[r["week"]] for r in rows),
            "avg_points": round(statistics.mean(pts), 2) if pts else None,
            "points_stdev": round(statistics.pstdev(pts), 2) if len(pts) > 1 else None,
            "points": round(sum(pts), 2),
            "optimal_points": round(optimal, 2),
            "bench_points_lost": round(bench_lost, 2),
            "lineup_efficiency": round(100 * (optimal - bench_lost) / optimal, 1) if optimal > 0 else None,
            "perfect_lineups": sum(r["points_left"] < 0.005 for r in rows),
            "losses_lineup_cost": sum(r["lost_to_lineup"] for r in rows),
            "worst_call": f"Wk {worst_call_row['week']}: {worst_call_row['worst_call']}" if worst_call_row else "",
            "best_lineup_wins": sum(r["best_lineup_result"] == "W" for r in rows),
            "best_lineup_losses": sum(r["best_lineup_result"] == "L" for r in rows),
            "best_lineup_ties": sum(r["best_lineup_result"] == "T" for r in rows),
            "both_best_wins": sum(r["both_best_result"] == "W" for r in rows),
            "both_best_losses": sum(r["both_best_result"] == "L" for r in rows),
            "both_best_ties": sum(r["both_best_result"] == "T" for r in rows),
        })
    for t in out:
        t["wins_left_on_bench"] = round(_wins(t["best_lineup_wins"], t["best_lineup_ties"])
                                        - _wins(t["wins"], t["ties"]), 1)
    # Worst manager = 1: most wins left on the bench, then lowest efficiency.
    for i, t in enumerate(sorted(out, key=lambda t: (-t["wins_left_on_bench"],
                                                     t["lineup_efficiency"] or 0)), 1):
        t["worst_manager_rank"] = i
    out.sort(key=lambda t: -t["luck"])
    for i, t in enumerate(out, 1):
        t["rank"] = i
    return out


def schedule_rows(schedules):
    return [{"team_name": a, "schedule_of": b, "wins": w, "losses": l, "ties": t, "actual": int(a == b)}
            for (a, b), (w, l, t) in sorted(schedules.items())]


def position_rows(players, weeks):
    """Started points per week by position for each team, vs the league average."""
    pts = defaultdict(float)
    starts = defaultdict(int)
    team_weeks = defaultdict(set)
    for r in players:
        w = _week(r["week"])
        if w not in weeks:
            continue
        team_weeks[r["team_name"]].add(w)
        if not _starter(r):
            continue
        pos = _pos(r)
        if pos not in POSITIONS:
            continue
        pts[(r["team_name"], pos)] += _f(r.get("points")) or 0.0
        starts[(r["team_name"], pos)] += 1
    teams = sorted(team_weeks)
    out = []
    for pos in POSITIONS:
        per_week = {t: pts[(t, pos)] / max(1, len(team_weeks[t])) for t in teams}
        if not any(per_week.values()):
            continue
        avg = statistics.mean(per_week.values())
        ranked = sorted(teams, key=lambda t: -per_week[t])
        for t in teams:
            out.append({
                "team_name": t, "position": pos, "starts": starts[(t, pos)],
                "points": round(pts[(t, pos)], 2),
                "points_per_week": round(per_week[t], 2),
                "league_avg_per_week": round(avg, 2),
                "vs_league": round(per_week[t] - avg, 2),
                "rank": ranked.index(t) + 1,
            })
    return out


def build(matchups, players):
    """Returns (teams, lineups, schedules, positions) row lists."""
    players = list(players)
    weeks = finished_weeks(players)
    games = load_games(matchups, weeks)
    template = lineup_template([r for r in players if _week(r["week"]) in weeks])
    lineups = lineup_weeks(players, games, template)
    schedules = schedule_records(games)
    teams = summarize(games, lineups, schedules)
    return teams, lineups, schedule_rows(schedules), position_rows(players, {w for w, *_ in games}), template


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def write_csv(rows, fields, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def print_summary(teams, template):
    order = ["QB", "WR", "RB", "TE", *FLEX_SLOTS, "K", "DEF"]
    ordered = sorted(template.items(), key=lambda sn: order.index(sn[0]) if sn[0] in order else 99)
    slots = ", ".join(f"{n} {s}" if n > 1 else s for s, n in ordered)
    print(f"\nLineup slots: {slots}")
    print("\nLuck (wins minus all-play expected wins) and lineup efficiency:")
    width = max((len(t["team_name"]) for t in teams), default=4)
    print(f"  {'Team':<{width}}  {'Record':>7}  {'Exp W':>6}  {'Luck':>6}  {'Sched':>6}  "
          f"{'Bench lost':>10}  {'Eff %':>6}  {'L by lineup':>11}")
    for t in teams:
        rec = _record((t["wins"], t["losses"], t["ties"]))
        print(f"  {t['team_name']:<{width}}  {rec:>7}  {t['expected_wins']:>6.2f}  {t['luck']:>+6.2f}  "
              f"{t['schedule_luck']:>+6.2f}  {t['bench_points_lost']:>10.1f}  "
              f"{t['lineup_efficiency'] or 0:>6.1f}  {t['losses_lineup_cost']:>11}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Luck and lineup insights from the season CSVs (no Yahoo calls)")
    ap.add_argument("--league-id", default=LEAGUE_ID_DEFAULT)
    ap.add_argument("--matchups-csv", default=None, help="Season matchups CSV (default yahoo_season_<league>.csv)")
    ap.add_argument("--players-csv", default=None,
                    help="Season players CSV (default yahoo_season_<league>_players.csv)")
    ap.add_argument("--luck-out", default=None)
    ap.add_argument("--lineups-out", default=None)
    ap.add_argument("--schedules-out", default=None)
    ap.add_argument("--positions-out", default=None)
    args = ap.parse_args(argv)

    base = f"yahoo_season_{args.league_id}"
    matchups_csv = args.matchups_csv or f"{base}.csv"
    players_csv = args.players_csv or f"{base}_players.csv"
    for p in (matchups_csv, players_csv):
        if not os.path.exists(p):
            raise SystemExit(f"Error: {p} not found. Run python main.py --season --source web first.")

    teams, lineups, schedules, positions, template = build(read_csv(matchups_csv), read_csv(players_csv))
    if not teams:
        raise SystemExit("Error: no finished weeks with scores in those CSVs yet.")
    outs = [
        (teams, LUCK_FIELDS, args.luck_out or f"{base}_luck.csv"),
        (lineups, LINEUP_FIELDS, args.lineups_out or f"{base}_lineups.csv"),
        (schedules, SCHEDULE_FIELDS, args.schedules_out or f"{base}_schedules.csv"),
        (positions, POSITION_FIELDS, args.positions_out or f"{base}_positions.csv"),
    ]
    print_summary(teams, template)
    print()
    for rows, fields, path in outs:
        write_csv(rows, fields, path)
        print(f"Wrote {len(rows)} rows to {path}")


if __name__ == "__main__":
    sys.exit(main())
