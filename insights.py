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
SOURCE_FIELDS = ["team_name", "started_points", "draft_points", "keeper_points", "pickup_points",
                 "trade_points", "other_points", "draft_share", "pickup_share", "trade_share",
                 "drafted_players", "drafted_still_rostered", "top_draft", "top_pickup", "top_trade"]
TRADE_FIELDS = ["txn_id", "date", "week", "team_a", "team_a_got", "team_a_value",
                "team_b", "team_b_got", "team_b_value", "winner", "margin"]
RECAP_FIELDS = [
    "team_name", "standing", "wins", "losses", "ties", "points", "points_rank",
    "luck", "luck_rank", "schedule_luck",
    "best_lineup_wins", "best_lineup_losses", "best_lineup_ties", "wins_left_on_bench",
    "lineup_efficiency", "lineup_rank",
    "draft_grade", "draft_score", "draft_rank",
    "moves_value", "moves_rank",
    "injury_net_lost", "injury_wins_lost", "injury_rank",
    "draft_share", "pickup_share", "trade_share",
    "mvp", "best_week", "worst_week", "best_move", "worst_call",
    "strength", "weakness", "summary",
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
    """[(week, team1, pts1, team2, pts2)] for finished regular-season weeks.

    Skips games marked is_playoffs=1 or with a status other than final (columns
    main.py adds at the end of newer matchups CSVs), and, for older CSVs without
    them, any week with fewer games than a normal week (playoffs, where some
    teams are off), so luck and schedules only compare full weeks."""
    games = []
    for m in matchups:
        w = _week(m["week"])
        p1, p2 = _f(m.get("team1_points")), _f(m.get("team2_points"))
        if p1 is None or p2 is None or (weeks is not None and w not in weeks):
            continue
        if str(m.get("is_playoffs", "")).strip() in ("1", "True", "true"):
            continue
        status = str(m.get("status", "") or "").strip().lower()
        if status and status != "final":
            continue
        games.append((w, m["team1"], p1, m["team2"], p2))
    per_week = defaultdict(int)
    for g in games:
        per_week[g[0]] += 1
    if per_week:
        full = max(per_week.values())
        games = [g for g in games if per_week[g[0]] == full]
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


# --------------------------------------------------------------------------
# Where started points came from (needs draft picks / transactions CSVs)
# --------------------------------------------------------------------------

def _pid(x):
    return str(x or "").rsplit(".p.", 1)[-1].strip()


def source_rows(players, weeks, picks=None, moves=None):
    """Started points per team split by how the team got the player: draft,
    keeper, pickup (add) or trade, using the latest such move on or before
    that week."""
    drafted = {}
    for p in picks or []:
        drafted[(p["fantasy_team"], _pid(p.get("player_id")))] = (
            "keeper" if str(p.get("is_keeper", "")).strip() in ("1", "True", "true") else "draft",
            p.get("player_name", ""))
    acq = defaultdict(list)
    for m in moves or []:
        kind = {"add": "pickup", "trade_in": "trade"}.get(m.get("type"))
        if kind and _f(m.get("week")) is not None:
            acq[(m["team"], _pid(m.get("player_id")))].append((_week(m["week"]), kind))
    for v in acq.values():
        v.sort()

    pts = defaultdict(lambda: defaultdict(float))
    by_player = defaultdict(lambda: defaultdict(float))  # (team, kind) -> player -> pts
    latest_week = defaultdict(int)
    roster_latest = defaultdict(set)
    rows = [r for r in players if _week(r["week"]) in weeks]
    for r in rows:
        latest_week[r["team_name"]] = max(latest_week[r["team_name"]], _week(r["week"]))
    for r in rows:
        team, w, pid = r["team_name"], _week(r["week"]), _pid(r.get("player_key"))
        if w == latest_week[team]:
            roster_latest[team].add(pid)
        if not _starter(r) or _slot(r) in IR_SLOTS:
            continue
        before = [k for wk, k in acq.get((team, pid), []) if wk <= w]
        if before:
            kind = before[-1]
        elif (team, pid) in drafted:
            kind = drafted[(team, pid)][0]
        elif acq.get((team, pid)):
            kind = acq[(team, pid)][0][1]  # move dated just after the week started
        else:
            kind = "other"
        p = _f(r.get("points")) or 0.0
        pts[team][kind] += p
        by_player[(team, kind)][r.get("player_name", "")] += p

    def top(team, kind):
        d = by_player.get((team, kind))
        if not d:
            return ""
        name, v = max(d.items(), key=lambda kv: kv[1])
        return f"{name} ({v:.1f})"

    out = []
    for team in sorted(pts):
        total = sum(pts[team].values())
        mine = [pid for (t, pid) in drafted if t == team]

        def share(*kinds):
            return round(100 * sum(pts[team][k] for k in kinds) / total, 1) if total else None
        out.append({
            "team_name": team,
            "started_points": round(total, 2),
            **{f"{k}_points": round(pts[team][k], 2) for k in ("draft", "keeper", "pickup", "trade", "other")},
            "draft_share": share("draft", "keeper"),
            "pickup_share": share("pickup"),
            "trade_share": share("trade"),
            "drafted_players": len(mine),
            "drafted_still_rostered": sum(pid in roster_latest[team] for pid in mine),
            "top_draft": top(team, "draft") or top(team, "keeper"),
            "top_pickup": top(team, "pickup"),
            "top_trade": top(team, "trade"),
        })
    return out


def trade_rows(moves):
    """One row per trade: what each side got and its value (started points over
    replacement level from transactions.py) for the team that got it."""
    trades = defaultdict(lambda: defaultdict(list))
    meta = {}
    for m in moves or []:
        if m.get("type") != "trade_in":
            continue
        trades[m["txn_id"]][m["team"]].append(m)
        meta[m["txn_id"]] = (m.get("date", ""), m.get("week", ""))
    out = []
    for tid, sides in trades.items():
        got = sorted(((team, sum(_f(x.get("value_for_team")) or 0.0 for x in ms),
                       ", ".join(x["player_name"] for x in ms)) for team, ms in sides.items()),
                     key=lambda s: -s[1])
        a = got[0]
        rest = got[1:] or [("", 0.0, "")]
        b = (" & ".join(s[0] for s in rest), sum(s[1] for s in rest), "; ".join(s[2] for s in rest))
        margin = a[1] - b[1]
        date, week = meta[tid]
        out.append({
            "txn_id": tid, "date": date, "week": week,
            "team_a": a[0], "team_a_got": a[2], "team_a_value": round(a[1], 1),
            "team_b": b[0], "team_b_got": b[2], "team_b_value": round(b[1], 1),
            "winner": a[0] if margin >= 1 else "Even",
            "margin": round(margin, 1),
        })
    out.sort(key=lambda r: str(r["date"]), reverse=True)
    return out


# --------------------------------------------------------------------------
# Season recap: one row per team pulling every tab together
# --------------------------------------------------------------------------

def _rank(rows, key, reverse=True):
    """{team: rank} by key (1 = best). Rows without a value get no rank."""
    have = [r for r in rows if r.get(key) is not None]
    ordered = sorted(have, key=lambda r: r[key], reverse=reverse)
    out = {}
    for i, r in enumerate(ordered, 1):  # ties share the better rank
        prev = ordered[i - 2] if i > 1 else None
        out[r["team_name"]] = out[prev["team_name"]] if prev and prev[key] == r[key] else i
    return out


def recap_rows(teams, lineups, players, weeks, sources=None, grades=None, moves_teams=None, injuries=None):
    """teams/lineups: from build(). The rest are CSV rows (optional)."""
    n = len(teams)
    by = {t["team_name"]: dict(t) for t in teams}
    for row in by.values():
        row["_wins"] = _wins(row["wins"], row["ties"])
    standing = {t: i for i, t in enumerate(
        sorted(by, key=lambda t: (-by[t]["_wins"], -by[t]["points"])), 1)}

    extra = {t: {} for t in by}
    for g in grades or []:
        if g.get("team") in extra:
            extra[g["team"]].update(draft_grade=g.get("grade", ""), draft_score=_f(g.get("draft_score")))
    for m in moves_teams or []:
        if m.get("team") in extra:
            extra[m["team"]].update(moves_value=_f(m.get("total_value")), best_move=m.get("best_move", ""))
    for j in injuries or []:
        if j.get("team_name") in extra:
            net = _f(j.get("regulars_net_points_lost"))
            extra[j["team_name"]].update(
                injury_net_lost=net if net is not None else _f(j.get("regulars_points_lost")),
                injury_wins_lost=int(_f(j.get("wins_lost_to_injury")) or 0))
    for s in sources or []:
        if s.get("team_name") in extra:
            extra[s["team_name"]].update({k: s.get(k) for k in ("draft_share", "pickup_share", "trade_share")})

    # MVP: most started points for the team.
    mvp = defaultdict(lambda: defaultdict(float))
    for r in players:
        if _week(r["week"]) in weeks and _starter(r):
            mvp[r["team_name"]][r.get("player_name", "")] += _f(r.get("points")) or 0.0

    flat = [{"team_name": t, **by[t], **extra[t]} for t in by]
    ranks = {
        "points": _rank(flat, "points"),
        "luck": _rank(flat, "luck"),
        "lineup": _rank(flat, "lineup_efficiency"),
        "draft": _rank(flat, "draft_score"),
        "moves": _rank(flat, "moves_value"),
        "injury": _rank(flat, "injury_net_lost", reverse=False),  # fewest lost = 1
    }
    labels = {"points": "scoring", "luck": "luck", "lineup": "lineup calls", "draft": "the draft",
              "moves": "waiver moves and trades", "injury": "staying healthy"}

    out = []
    for t in sorted(by, key=lambda t: standing[t]):
        row, ex = by[t], extra[t]
        weeks_t = [r for r in lineups if r["team_name"] == t]
        best = max(weeks_t, key=lambda r: r["points"], default=None)
        worst = min(weeks_t, key=lambda r: r["points"], default=None)
        top = max(mvp[t].items(), key=lambda kv: kv[1], default=None)
        mine = {k: v[t] for k, v in ranks.items() if t in v}
        # Strength/weakness among the "why" factors, not raw scoring.
        factors = {k: v for k, v in mine.items() if k != "points"}
        strength = min(factors, key=factors.get) if factors else None
        weakness = max(factors, key=factors.get) if factors else None
        rec = _record((row["wins"], row["losses"], row["ties"]))
        bits = [f"Finished {_ordinal(standing[t])} of {n} at {rec}"]
        if row["wins_left_on_bench"] > 0:
            bits.append(f"would have been {_record((row['best_lineup_wins'], row['best_lineup_losses'], row['best_lineup_ties']))} "
                        "with the best lineup every week")
        luck = row["luck"]
        if abs(luck) >= 1:
            bits.append(f"{'won' if luck > 0 else 'lost'} {abs(luck):.1f} more games than its scores deserved")
        summary = ", ".join(bits) + "."
        if strength:
            summary += f" Best at {labels[strength]} ({_ordinal(factors[strength])})"
            summary += f", worst at {labels[weakness]} ({_ordinal(factors[weakness])})." if weakness != strength else "."
        out.append({
            "team_name": t, "standing": standing[t],
            "wins": row["wins"], "losses": row["losses"], "ties": row["ties"],
            "points": row["points"], "points_rank": mine.get("points"),
            "luck": luck, "luck_rank": mine.get("luck"), "schedule_luck": row["schedule_luck"],
            "best_lineup_wins": row["best_lineup_wins"], "best_lineup_losses": row["best_lineup_losses"],
            "best_lineup_ties": row["best_lineup_ties"], "wins_left_on_bench": row["wins_left_on_bench"],
            "lineup_efficiency": row["lineup_efficiency"], "lineup_rank": mine.get("lineup"),
            "draft_grade": ex.get("draft_grade", ""), "draft_score": ex.get("draft_score"),
            "draft_rank": mine.get("draft"),
            "moves_value": ex.get("moves_value"), "moves_rank": mine.get("moves"),
            "injury_net_lost": ex.get("injury_net_lost"), "injury_wins_lost": ex.get("injury_wins_lost"),
            "injury_rank": mine.get("injury"),
            "draft_share": ex.get("draft_share"), "pickup_share": ex.get("pickup_share"),
            "trade_share": ex.get("trade_share"),
            "mvp": f"{top[0]} ({top[1]:.1f})" if top else "",
            "best_week": f"Wk {best['week']}: {best['points']:g} vs {best['opponent_name']} ({best['result']})" if best else "",
            "worst_week": f"Wk {worst['week']}: {worst['points']:g} vs {worst['opponent_name']} ({worst['result']})" if worst else "",
            "best_move": ex.get("best_move", ""),
            "worst_call": row["worst_call"],
            "strength": labels[strength] if strength else "",
            "weakness": labels[weakness] if weakness and weakness != strength else "",
            "summary": summary,
        })
    return out


def _ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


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


def default_year():
    from datetime import date
    d = date.today()
    return d.year if d.month >= 8 else d.year - 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Luck and lineup insights from the season CSVs (no Yahoo calls)")
    ap.add_argument("--league-id", default=LEAGUE_ID_DEFAULT)
    ap.add_argument("--matchups-csv", default=None, help="Season matchups CSV (default yahoo_season_<league>.csv)")
    ap.add_argument("--players-csv", default=None,
                    help="Season players CSV (default yahoo_season_<league>_players.csv)")
    ap.add_argument("--draft-picks-csv", default=None,
                    help="draft.py picks CSV (default yahoo_draft_<year>_picks.csv if it exists)")
    ap.add_argument("--transactions-csv", default=None,
                    help="transactions.py moves CSV (default yahoo_transactions_<year>.csv if it exists)")
    ap.add_argument("--draft-grades-csv", default=None,
                    help="draft.py grades CSV (default yahoo_draft_<year>_grades.csv if it exists)")
    ap.add_argument("--transaction-teams-csv", default=None,
                    help="transactions.py teams CSV (default yahoo_transactions_<year>_teams.csv if it exists)")
    ap.add_argument("--injuries-csv", default=None,
                    help="Injuries CSV from main.py (default yahoo_season_<league>_injuries.csv if it exists)")
    ap.add_argument("--year", type=int, default=None, help="Season year for the default file names")
    ap.add_argument("--luck-out", default=None)
    ap.add_argument("--lineups-out", default=None)
    ap.add_argument("--schedules-out", default=None)
    ap.add_argument("--positions-out", default=None)
    ap.add_argument("--sources-out", default=None)
    ap.add_argument("--trades-out", default=None)
    ap.add_argument("--recap-out", default=None)
    args = ap.parse_args(argv)

    base = f"yahoo_season_{args.league_id}"
    matchups_csv = args.matchups_csv or f"{base}.csv"
    players_csv = args.players_csv or f"{base}_players.csv"
    for p in (matchups_csv, players_csv):
        if not os.path.exists(p):
            raise SystemExit(f"Error: {p} not found. Run python main.py --season --source web first.")

    players = read_csv(players_csv)
    teams, lineups, schedules, positions, template = build(read_csv(matchups_csv), players)
    if not teams:
        raise SystemExit("Error: no finished weeks with scores in those CSVs yet.")
    outs = [
        (teams, LUCK_FIELDS, args.luck_out or f"{base}_luck.csv"),
        (lineups, LINEUP_FIELDS, args.lineups_out or f"{base}_lineups.csv"),
        (schedules, SCHEDULE_FIELDS, args.schedules_out or f"{base}_schedules.csv"),
        (positions, POSITION_FIELDS, args.positions_out or f"{base}_positions.csv"),
    ]
    year = args.year or default_year()
    picks_csv = args.draft_picks_csv or f"yahoo_draft_{year}_picks.csv"
    moves_csv = args.transactions_csv or f"yahoo_transactions_{year}.csv"
    picks = read_csv(picks_csv) if os.path.exists(picks_csv) else None
    moves = read_csv(moves_csv) if os.path.exists(moves_csv) else None
    weeks = {r["week"] for r in lineups}
    sources = None
    if picks is not None or moves is not None:
        sources = source_rows(players, weeks, picks, moves)
        outs.append((sources, SOURCE_FIELDS, args.sources_out or f"{base}_sources.csv"))
    else:
        print(f"No {picks_csv} or {moves_csv}: skipping where-points-came-from.")
    if moves is not None:
        outs.append((trade_rows(moves), TRADE_FIELDS, args.trades_out or f"{base}_trades.csv"))

    def optional(path):
        return read_csv(path) if path and os.path.exists(path) else None
    recap = recap_rows(
        teams, lineups, players, weeks, sources,
        grades=optional(args.draft_grades_csv or f"yahoo_draft_{year}_grades.csv"),
        moves_teams=optional(args.transaction_teams_csv or f"yahoo_transactions_{year}_teams.csv"),
        injuries=optional(args.injuries_csv or f"{base}_injuries.csv"),
    )
    outs.append((recap, RECAP_FIELDS, args.recap_out or f"{base}_recap.csv"))
    print_summary(teams, template)
    print()
    for rows, fields, path in outs:
        write_csv(rows, fields, path)
        print(f"Wrote {len(rows)} rows to {path}")


if __name__ == "__main__":
    sys.exit(main())
