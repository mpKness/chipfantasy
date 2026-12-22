"""
All-time stats: every season you've pulled, added up by manager. No Yahoo page loads.

    python alltime.py
    python alltime.py --seasons-dir app_data/seasons --years 2024,2025,2026

Reads each season's folder (app_data/seasons/<year>/, as the web app's refresh
writes them) and writes to app_data/alltime/:

  managers.csv  one row per manager: titles, playoff trips, career record,
                luck, wins left on the bench, close losses, nemesis
  seasons.csv   one row per manager per season: team name, record, seed, finish,
                and how the team was matched to the manager
  records.csv   the record book: top 10 in each category
  h2h.csv       every manager's record against every other manager
  players.csv   points each player started for each manager, and how many seasons
                the manager had him
  moves.csv     best draft steals, worst busts, best pickups and most lopsided trades

Who's who: teams change names from year to year, so stats follow the manager's
Yahoo nickname (team1_manager / team2_manager in the matchups CSV). --names-file
holds corrections, {"2025": {"<team id or name>": "Mike"}}, and they win over
Yahoo. A team with neither is matched to a manager who used the same team name in
another season, else it stands on its own under its team name. If two teams share a
nickname in one season, both get the team name added ("Mike (Trash Cans)").

What counts: final regular-season games, and playoff games between teams still in
the running for the title. Placement and consolation games don't count anywhere.
Career records are regular season only, with playoff records kept separately.
Streaks, the record book and head-to-head use both.
"""

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict

import playoffs
import records
from insights import _f, _pos, _starter, _week, read_csv, write_csv

HERE = os.path.dirname(os.path.abspath(__file__))
SEASONS_DIR = os.path.join(HERE, "app_data", "seasons")
HEARTBREAK = 5.0     # a loss by less than this is a heartbreaker
TOP = 10             # rows per record-book category
PLAYERS_PER_MANAGER = 15

INPUTS = ["matchups", "players", "luck", "whatif", "bracket", "draft_picks", "draft_grades",
          "transactions", "trades"]

MANAGER_FIELDS = [
    "manager", "trophy_rank", "rank", "seasons", "years", "team_name",
    "titles", "title_years", "runner_ups", "playoff_trips", "last_places", "last_place_years",
    "wins", "losses", "ties", "win_pct", "points", "points_per_game",
    "playoff_wins", "playoff_losses",
    "luck", "expected_wins", "wins_left_on_bench", "bench_points_lost", "lineup_efficiency",
    "worst_manager_awards", "worst_manager_rank",
    "heartbreak_losses", "heartbreak_rank", "best_points_in_loss", "best_loss",
    "nemesis", "nemesis_record", "favorite_victim", "favorite_victim_record",
]
SEASON_FIELDS = [
    "year", "manager", "team_name", "team_id", "yahoo_name", "matched_by", "check",
    "seed", "wins", "losses", "ties", "points", "made_playoffs", "result", "last_place",
    "luck", "wins_left_on_bench", "worst_manager_rank", "draft_grade",
]
RECORD_FIELDS = ["category", "rank", "value", "manager", "team_name", "opponent", "opponent_team",
                 "year", "week", "detail"]
H2H_FIELDS = ["manager", "opponent", "wins", "losses", "ties", "playoff_wins", "playoff_losses",
              "points_for", "points_against", "last_meeting"]
PLAYER_FIELDS = ["manager", "player_name", "position", "points", "starts", "seasons", "years",
                 "best_season", "rank", "player_id"]
MOVE_FIELDS = ["kind", "rank", "manager", "team_name", "year", "description", "value"]

OUTPUTS = {
    "managers": MANAGER_FIELDS, "seasons": SEASON_FIELDS, "records": RECORD_FIELDS,
    "h2h": H2H_FIELDS, "players": PLAYER_FIELDS, "moves": MOVE_FIELDS,
}


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------

def load_seasons(seasons_dir, years=None):
    """{"2025": {"matchups": rows, "players": rows, ...}} for the seasons with matchups."""
    out = {}
    if not os.path.isdir(seasons_dir):
        return out
    for year in sorted(os.listdir(seasons_dir)):
        folder = os.path.join(seasons_dir, year)
        if not re.fullmatch(r"\d{4}", year) or (years and year not in years):
            continue
        data = {}
        for name in INPUTS:
            path = os.path.join(folder, f"{name}.csv")
            data[name] = read_csv(path) if os.path.exists(path) else []
        if data["matchups"]:
            out[year] = data
    return out


def load_names(path):
    if not path or not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# --------------------------------------------------------------------------
# Who's who
# --------------------------------------------------------------------------

def _team_id(key):
    """"470.l.199661.t.8" -> "8"."""
    m = re.search(r"(?:^|\.)t\.(\d+)$", str(key or ""))
    return m.group(1) if m else ""


def season_teams(data):
    """[{team_id, names, team_name (latest), yahoo_name}] for one season."""
    id_of = {}
    for r in data["players"]:
        if _team_id(r.get("team_key")):
            id_of[r["team_name"]] = _team_id(r["team_key"])
    teams = {}
    for m in sorted(data["matchups"], key=lambda m: _week(m["week"])):
        for side in ("team1", "team2"):
            name = m[side]
            tid = _team_id(m.get(f"{side}_key")) or id_of.get(name, "")
            t = teams.setdefault(tid or name, {"team_id": tid, "names": set(), "nicks": Counter()})
            t["names"].add(name)
            t["team_name"] = name
            nick = " ".join((m.get(f"{side}_manager") or "").split())
            if nick and "hidden" not in nick.lower():
                t["nicks"][nick] += 1
    for t in teams.values():
        t["yahoo_name"] = t["nicks"].most_common(1)[0][0] if t["nicks"] else ""
    return list(teams.values())


def match_managers(seasons, overrides=None):
    """[{year, team_id, names, team_name, yahoo_name, manager, matched_by, check}], one per
    team per season. See "Who's who" at the top for the rules."""
    entries = []
    for year, data in seasons.items():
        fixes = (overrides or {}).get(year) or {}
        for t in season_teams(data):
            fix = " ".join(str(fixes.get(t["team_id"]) or fixes.get(t["team_name"]) or "").split())
            entries.append({**t, "year": year, "check": "",
                            "manager": fix or t["yahoo_name"],
                            "matched_by": "you" if fix else "yahoo" if t["yahoo_name"] else ""})

    # Two teams with one nickname in the same season: tell them apart by team name, in every season.
    seen = Counter((e["year"], e["manager"].casefold()) for e in entries if e["manager"])
    shared = {name for (_year, name), n in seen.items() if n > 1}
    for e in entries:
        name = e["manager"]
        if name.casefold() not in shared:
            continue
        if e["matched_by"] == "yahoo" or seen[(e["year"], name.casefold())] > 1:
            e["manager"] = f"{name} ({e['team_name']})"
            e["check"] = f"More than one manager is called {name}"

    # No name: whoever used the same team name in another season.
    by_team = defaultdict(set)
    taken = set()
    for e in entries:
        if e["manager"]:
            taken.add((e["year"], e["manager"].casefold()))
            for n in e["names"]:
                by_team[n.casefold()].add(e["manager"])
    for e in entries:
        if e["manager"]:
            continue
        found = {m for n in e["names"] for m in by_team.get(n.casefold(), ())}
        who = next(iter(found)) if len(found) == 1 else ""
        if who and (e["year"], who.casefold()) not in taken:
            e["manager"], e["matched_by"] = who, "team name"
            e["check"] = "Matched by team name only"
            taken.add((e["year"], who.casefold()))
        else:
            e["manager"], e["matched_by"] = e["team_name"], "none"
            e["check"] = "No manager name for this season yet"

    # One spelling per manager: the newest season's.
    spelling = {}
    for e in sorted(entries, key=lambda e: e["year"]):
        spelling[e["manager"].casefold()] = e["manager"]
    for e in entries:
        e["manager"] = spelling[e["manager"].casefold()]
    return entries


# --------------------------------------------------------------------------
# Games
# --------------------------------------------------------------------------

def season_results(data):
    """(bracket rows, {team name: what-if row}) from the season's playoffs.py files, or worked
    out here when they're missing."""
    if data["bracket"] and data["whatif"]:
        games, teams = data["bracket"], data["whatif"]
    else:
        games, teams, _n = playoffs.build(data["matchups"], playoff_teams=records.PLAYOFF_TEAMS)
    return games, {t["team_name"]: t for t in teams}


def load_games(year, data, bracket, who):
    """Every game that counts, oldest first, with a manager on each side:
    {year, week, playoffs, round, a, a_team, a_pts, b, b_team, b_pts, winner (manager or "")}."""
    title_games = {(_week(g["week"]), frozenset((g["team1"], g["team2"]))): g
                   for g in bracket if g["bracket"] == "playoffs" and g["team2"] and g["week"] != ""}
    out = []
    for m in data["matchups"]:
        t1, t2 = m["team1"], m["team2"]
        p1, p2 = _f(m.get("team1_points")), _f(m.get("team2_points"))
        if (m.get("status") or records.FINAL) != records.FINAL or p1 is None or p2 is None:
            continue
        rnd = ""
        win = t1 if p1 > p2 else t2 if p2 > p1 else ""
        if not records.counts_toward_record(m):
            g = title_games.get((_week(m["week"]), frozenset((t1, t2))))
            if g is None:
                continue
            rnd, win = g["round"], g["winner"] or win
        a, b = who[t1], who[t2]
        out.append({"year": year, "week": _week(m["week"]), "playoffs": bool(rnd), "round": rnd,
                    "a": a, "a_team": t1, "a_pts": p1, "b": b, "b_team": t2, "b_pts": p2,
                    "winner": a if win == t1 else b if win == t2 else ""})
    return sorted(out, key=lambda g: g["week"])


def sides(games):
    """Each game once per manager: {..., me, my_team, pts, opp, opp_team, opp_pts, result}."""
    for g in games:
        for me, opp in (("a", "b"), ("b", "a")):
            yield {"year": g["year"], "week": g["week"], "playoffs": g["playoffs"], "round": g["round"],
                   "me": g[me], "my_team": g[f"{me}_team"], "pts": g[f"{me}_pts"],
                   "opp": g[opp], "opp_team": g[f"{opp}_team"], "opp_pts": g[f"{opp}_pts"],
                   "result": "T" if not g["winner"] else "W" if g["winner"] == g[me] else "L"}


# --------------------------------------------------------------------------
# Tables
# --------------------------------------------------------------------------

def _record(w, l, t=0):
    return f"{w}-{l}" + (f"-{t}" if t else "")


def season_rows(entries, seasons, results):
    out = []
    for e in entries:
        data = seasons[e["year"]]
        find = lambda rows, key="team_name": next((r for r in rows if r.get(key) in e["names"]), {})  # noqa: E731
        res = find(results[e["year"]].values())
        luck = find(data["luck"])
        n = len(results[e["year"]])
        # Seeds are settled once a playoff week has been pulled.
        settled = any(playoffs._is_playoffs(m) for m in data["matchups"])
        seed = int(_f(res.get("seed")) or 0)
        out.append({
            **{k: e[k] for k in ("year", "manager", "team_name", "team_id", "yahoo_name", "matched_by", "check")},
            "seed": seed or None,
            **{k: int(_f(res.get(k)) or 0) for k in ("wins", "losses", "ties")},
            "points": _f(res.get("points")) or 0.0,
            "made_playoffs": int(_f(res.get("made_playoffs")) or 0) if settled else None,
            "result": (res.get("playoff_result") or "") if settled else "Regular season",
            "last_place": int(seed == n) if settled else None,
            "luck": _f(luck.get("luck")),
            "wins_left_on_bench": _f(luck.get("wins_left_on_bench")),
            "worst_manager_rank": _f(luck.get("worst_manager_rank")),
            "draft_grade": find(data["draft_grades"], "team").get("grade", ""),
            "_expected": _f(luck.get("expected_wins")), "_bench": _f(luck.get("bench_points_lost")),
            "_started": _f(luck.get("points")), "_optimal": _f(luck.get("optimal_points")),
        })
    out.sort(key=lambda r: (-int(r["year"]), r["seed"] or 99))
    return out


def h2h_rows(played):
    by = {}
    for s in played:
        r = by.setdefault((s["me"], s["opp"]), {
            "manager": s["me"], "opponent": s["opp"], "wins": 0, "losses": 0, "ties": 0,
            "playoff_wins": 0, "playoff_losses": 0, "points_for": 0.0, "points_against": 0.0})
        r[{"W": "wins", "L": "losses", "T": "ties"}[s["result"]]] += 1
        if s["playoffs"] and s["result"] != "T":
            r["playoff_wins" if s["result"] == "W" else "playoff_losses"] += 1
        r["points_for"] += s["pts"]
        r["points_against"] += s["opp_pts"]
        r["last_meeting"] = f"{s['year']} wk {s['week']}: {s['result']} {s['pts']:g}-{s['opp_pts']:g}"
    for r in by.values():
        r["points_for"], r["points_against"] = round(r["points_for"], 2), round(r["points_against"], 2)
    return sorted(by.values(), key=lambda r: (r["manager"].casefold(), r["opponent"].casefold()))


def _sum(rows, key):
    vals = [r[key] for r in rows if r[key] is not None]
    return round(sum(vals), 2) if vals else None


def _rank_by(rows, field, key):
    """Number rows 1.. by key (smallest first); equal keys share a rank."""
    last, rank = None, 0
    for i, r in enumerate(sorted(rows, key=key), 1):
        if key(r) != last:
            last, rank = key(r), i
        r[field] = rank


def manager_rows(srows, played, h2h):
    by = defaultdict(list)
    for r in srows:
        by[r["manager"]].append(r)
    out = []
    for manager, rs in by.items():
        mine = [s for s in played if s["me"] == manager]
        season = [s for s in mine if not s["playoffs"]]
        w, l, t = (sum(s["result"] == x for s in season) for x in "WLT")
        points = sum(s["pts"] for s in season)
        losses = [s for s in mine if s["result"] == "L"]
        best_loss = max(losses, key=lambda s: s["pts"], default=None)
        started, optimal = _sum(rs, "_started"), _sum(rs, "_optimal")
        years = lambda ok: ", ".join(sorted(r["year"] for r in rs if ok(r)))  # noqa: E731
        row = {
            "manager": manager, "seasons": len(rs), "years": years(lambda r: True),
            "team_name": rs[0]["team_name"],
            "titles": sum(r["result"] == "Champion" for r in rs),
            "title_years": years(lambda r: r["result"] == "Champion"),
            "runner_ups": sum(r["result"] == "Runner-up" for r in rs),
            "playoff_trips": sum(r["made_playoffs"] or 0 for r in rs),
            "last_places": sum(r["last_place"] or 0 for r in rs),
            "last_place_years": years(lambda r: r["last_place"]),
            "wins": w, "losses": l, "ties": t,
            "win_pct": round((w + t / 2) / len(season), 3) if season else None,
            "points": round(points, 2),
            "points_per_game": round(points / len(season), 2) if season else None,
            "playoff_wins": sum(s["playoffs"] and s["result"] == "W" for s in mine),
            "playoff_losses": sum(s["playoffs"] and s["result"] == "L" for s in mine),
            "luck": _sum(rs, "luck"), "expected_wins": _sum(rs, "_expected"),
            "wins_left_on_bench": _sum(rs, "wins_left_on_bench"),
            "bench_points_lost": _sum(rs, "_bench"),
            "lineup_efficiency": round(100 * started / optimal, 1) if started and optimal else None,
            "worst_manager_awards": sum(r["worst_manager_rank"] == 1 for r in rs),
            "heartbreak_losses": sum(s["opp_pts"] - s["pts"] < HEARTBREAK for s in losses),
            "best_points_in_loss": best_loss["pts"] if best_loss else None,
            "best_loss": (f"{best_loss['pts']:g}-{best_loss['opp_pts']:g} to {best_loss['opp']}, "
                          f"{best_loss['year']} wk {best_loss['week']}") if best_loss else "",
        }
        # Nemesis and favorite victim: the most games below / above .500 against one manager.
        foes = [r for r in h2h if r["manager"] == manager]
        net = lambda r: (r["wins"] - r["losses"], r["points_for"] - r["points_against"])  # noqa: E731
        worst, best = min(foes, key=net, default=None), max(foes, key=net, default=None)
        if worst and worst["wins"] < worst["losses"]:
            row["nemesis"] = worst["opponent"]
            row["nemesis_record"] = _record(worst["wins"], worst["losses"], worst["ties"])
        if best and best["wins"] > best["losses"]:
            row["favorite_victim"] = best["opponent"]
            row["favorite_victim_record"] = _record(best["wins"], best["losses"], best["ties"])
        out.append(row)
    _rank_by(out, "trophy_rank", lambda r: (-r["titles"], -r["runner_ups"], -r["playoff_trips"],
                                            -(r["win_pct"] or 0)))
    _rank_by(out, "rank", lambda r: (-(r["win_pct"] or 0), -r["points"]))
    _rank_by(out, "heartbreak_rank", lambda r: (-r["heartbreak_losses"], -(r["best_points_in_loss"] or 0)))
    _rank_by([r for r in out if r["wins_left_on_bench"] is not None], "worst_manager_rank",
             lambda r: (-r["wins_left_on_bench"], r["lineup_efficiency"] or 0))
    return sorted(out, key=lambda r: r["trophy_rank"])


def streaks(played):
    """Every unbroken run of wins or losses: {manager, kind, games: [...], active}. A run carries
    over from one season to the next, but not over a season the manager isn't in."""
    out = []
    by = defaultdict(list)
    for s in played:
        by[s["me"]].append(s)
    for manager, games in by.items():
        run = None
        for s in games:
            gap = run and int(s["year"]) - int(run["games"][-1]["year"]) > 1
            if run and (gap or s["result"] != run["kind"]):
                out.append(run)
                run = None
            if s["result"] == "T":
                continue
            if run is None:
                run = {"manager": manager, "kind": s["result"], "games": [], "active": False}
            run["games"].append(s)
        if run:
            run["active"] = True
            out.append(run)
    return out


def record_rows(games, played, srows):
    out = []

    def add(category, items):
        for i, r in enumerate(items[:TOP], 1):
            out.append({"category": category, "rank": i, **r})

    def side(s, value, detail=""):
        return {"value": round(value, 2), "manager": s["me"], "team_name": s["my_team"], "opponent": s["opp"],
                "opponent_team": s["opp_team"], "year": s["year"], "week": s["week"],
                "detail": ", ".join(x for x in (detail, s["round"]) if x)}

    score = lambda s: f"{s['pts']:g}-{s['opp_pts']:g}"  # noqa: E731
    wins = [s for s in played if s["result"] == "W"]
    losses = [s for s in played if s["result"] == "L"]
    # A playoff tie sends the higher seed through; it's not a "closest win".
    decided = [s for s in wins if s["pts"] != s["opp_pts"]]
    margin = lambda s: s["pts"] - s["opp_pts"]  # noqa: E731
    pts = lambda s: s["pts"]  # noqa: E731
    add("Highest score", [side(s, pts(s), score(s)) for s in sorted(played, key=pts, reverse=True)[:TOP]])
    add("Lowest score", [side(s, pts(s), score(s)) for s in sorted(played, key=pts)[:TOP]])
    add("Biggest blowout", [side(s, margin(s), score(s)) for s in sorted(decided, key=margin, reverse=True)[:TOP]])
    add("Closest game", [side(s, margin(s), score(s)) for s in sorted(decided, key=margin)[:TOP]])
    add("Most points in a loss", [side(s, pts(s), score(s)) for s in sorted(losses, key=pts, reverse=True)[:TOP]])
    add("Fewest points in a win", [side(s, pts(s), score(s)) for s in sorted(wins, key=pts)[:TOP]])
    total = lambda g: g["a_pts"] + g["b_pts"]  # noqa: E731
    shootouts = []
    for g in sorted(games, key=total, reverse=True)[:TOP]:
        first = max(sides([g]), key=lambda s: (s["result"] == "W", s["pts"]))
        shootouts.append(side(first, total(g), score(first)))
    add("Highest-scoring game", shootouts)

    runs = streaks(played)
    for kind, category in (("W", "Longest win streak"), ("L", "Longest losing streak")):
        # Ties go to the more recent run.
        mine = sorted((r for r in runs if r["kind"] == kind),
                      key=lambda r: (len(r["games"]), r["games"][-1]["year"], r["games"][-1]["week"]), reverse=True)
        add(category, [{
            "value": len(r["games"]), "manager": r["manager"], "team_name": r["games"][-1]["my_team"],
            "year": r["games"][-1]["year"], "week": r["games"][-1]["week"],
            "detail": f"{r['games'][0]['year']} wk {r['games'][0]['week']} to "
                      + ("now" if r["active"] and r["games"][-1]["year"] == played[-1]["year"]
                         else f"{r['games'][-1]['year']} wk {r['games'][-1]['week']}"),
        } for r in mine[:TOP]])

    done = [r for r in srows if r["made_playoffs"] is not None and r["wins"] + r["losses"] + r["ties"]]
    pct = lambda r: (r["wins"] + r["ties"] / 2) / (r["wins"] + r["losses"] + r["ties"])  # noqa: E731

    def season(r, value):
        return {"value": value, "manager": r["manager"], "team_name": r["team_name"], "year": r["year"],
                "detail": ", ".join(x for x in (_record(r["wins"], r["losses"], r["ties"]), r["result"]) if x)}

    ppg = lambda r: round(r["points"] / (r["wins"] + r["losses"] + r["ties"]), 2)  # noqa: E731
    add("Best regular season", [season(r, round(100 * pct(r), 1)) for r in
                                sorted(done, key=lambda r: (-pct(r), -r["points"]))])
    add("Worst regular season", [season(r, round(100 * pct(r), 1)) for r in
                                 sorted(done, key=lambda r: (pct(r), r["points"]))])
    add("Most points per game in a season", [season(r, ppg(r)) for r in sorted(done, key=ppg, reverse=True)])
    return out


def player_rows(seasons, who, played):
    """Points each player started for each manager. Only weeks whose game counts add points;
    any week on the roster counts as having him that season."""
    counted = {(s["year"], s["week"], s["my_team"]) for s in played}
    by = {}
    for year, data in seasons.items():
        for r in data["players"]:
            manager = who[year].get(r["team_name"])
            pid = str(r.get("player_key") or "").split(".p.")[-1] or r["player_name"]
            if not manager:
                continue
            p = by.setdefault((manager, pid), {"manager": manager, "player_id": pid, "starts": 0,
                                               "position": "", "by_year": defaultdict(float)})
            p["player_name"] = r["player_name"]
            p["position"] = _pos(r) or p["position"]
            p["by_year"][year] += 0.0
            pts = _f(r.get("points"))
            if _starter(r) and pts is not None and (year, _week(r["week"]), r["team_name"]) in counted:
                p["by_year"][year] += pts
                p["starts"] += 1
    groups = defaultdict(list)
    for p in by.values():
        years = p.pop("by_year")
        best = max(years, key=lambda y: years[y])
        p.update(points=round(sum(years.values()), 2), seasons=len(years), years=", ".join(sorted(years)),
                 best_season=f"{best}: {years[best]:.1f}")
        groups[p["manager"]].append(p)
    out = []
    for manager in sorted(groups, key=str.casefold):
        for i, p in enumerate(sorted(groups[manager], key=lambda p: (-p["points"], p["player_name"])), 1):
            p["rank"] = i
            if i <= PLAYERS_PER_MANAGER or p["seasons"] > 1:
                out.append(p)
    return out


def move_rows(seasons, who):
    picks, adds, trades = [], [], []
    for year, data in seasons.items():
        def row(team, value, description):
            return {"manager": who[year].get(team, team), "team_name": team, "year": year,
                    "value": round(value, 1), "description": description}

        for p in data["draft_picks"]:
            v = _f(p.get("surplus"))
            if v is None or str(p.get("is_keeper")) in ("1", "1.0", "True"):
                continue
            picks.append(row(p["fantasy_team"], v, f"{p['player_name']}, round {p['round']} "
                             f"(pick {p['overall_pick']}), {_f(p.get('season_points')) or 0:.0f} pts"))
        for t in data["transactions"]:
            v = _f(t.get("value_for_team"))
            if t.get("type") == "add" and v is not None:
                adds.append(row(t["team"], v, f"{t['player_name']}, week {t['week']}, started "
                                f"{t['weeks_started']} times for {_f(t.get('started_points')) or 0:.0f} pts"))
        for t in data["trades"]:
            v = _f(t.get("margin"))
            if t.get("winner") in ("", None, "Even") or v is None:
                continue
            other = " & ".join(who[year].get(x, x) for x in str(t["team_b"]).split(" & ")) \
                if t["team_b"] not in who[year] else who[year][t["team_b"]]
            trades.append(row(t["team_a"], v, f"Got {t['team_a_got']} from {other} for {t['team_b_got']}"))
    out = []
    for kind, rows, best_first in (("Draft steal", picks, True), ("Draft bust", picks, False),
                                   ("Pickup", adds, True), ("Trade", trades, True)):
        good = [r for r in rows if (r["value"] > 0) == best_first]
        for i, r in enumerate(sorted(good, key=lambda r: r["value"], reverse=best_first)[:TOP], 1):
            out.append({"kind": kind, "rank": i, **r})
    return out


def build(seasons, overrides=None):
    """{"managers": rows, "seasons": rows, ...} for every season in load_seasons()'s shape."""
    entries = match_managers(seasons, overrides)
    who = {year: {} for year in seasons}  # year -> {team name: manager}
    for e in entries:
        for n in e["names"]:
            who[e["year"]][n] = e["manager"]
    results, games = {}, []
    for year, data in sorted(seasons.items()):
        bracket, results[year] = season_results(data)
        games += load_games(year, data, bracket, who[year])
    played = list(sides(games))
    srows = season_rows(entries, seasons, results)
    h2h = h2h_rows(played)
    return {
        "managers": manager_rows(srows, played, h2h),
        "seasons": srows,
        "records": record_rows(games, played, srows),
        "h2h": h2h,
        "players": player_rows(seasons, who, played),
        "moves": move_rows(seasons, who),
    }


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description="All-time stats from every season's CSVs (no Yahoo calls)")
    ap.add_argument("--seasons-dir", default=SEASONS_DIR,
                    help="Folder with one folder of CSVs per season (default app_data/seasons)")
    ap.add_argument("--years", default="", help="Only these seasons, e.g. 2024,2025 (default: all of them)")
    ap.add_argument("--names-file", default=None,
                    help="Manager name corrections (default managers.json next to the seasons folder)")
    ap.add_argument("--out-dir", default=None, help="Where the CSVs go (default alltime/ next to the seasons folder)")
    for name in OUTPUTS:
        ap.add_argument(f"--{name}-out", default=None, help=f"Default <out-dir>/{name}.csv")
    args = ap.parse_args(argv)

    parent = os.path.dirname(os.path.abspath(args.seasons_dir))
    years = {y.strip() for y in args.years.split(",") if y.strip()}
    seasons = load_seasons(args.seasons_dir, years)
    if not seasons:
        raise SystemExit(f"Error: no season with matchups in {args.seasons_dir}. Refresh one in the web app first.")
    tables = build(seasons, load_names(args.names_file or os.path.join(parent, "managers.json")))

    print(f"Seasons: {', '.join(seasons)}. {len(tables['managers'])} managers.")
    for r in tables["managers"]:
        print(f"  {r['manager']}: {r['titles']} titles, {_record(r['wins'], r['losses'], r['ties'])}, "
              f"{r['seasons']} seasons")
    unsure = [r for r in tables["seasons"] if r["check"]]
    if unsure:
        print(f"{len(unsure)} teams aren't matched to a manager for sure; see the check column in the seasons CSV.")
    out_dir = args.out_dir or os.path.join(parent, "alltime")
    for name, fields in OUTPUTS.items():
        path = getattr(args, f"{name}_out") or os.path.join(out_dir, f"{name}.csv")
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        write_csv(tables[name], fields, path)
        print(f"Wrote {len(tables[name])} rows to {path}")


if __name__ == "__main__":
    sys.exit(main())
