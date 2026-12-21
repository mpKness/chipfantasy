"""
Rate every waiver/free-agent pickup, drop and trade by the value it brought.

    python transactions.py                    # uses yahoo_season_199661_players.csv
    python transactions.py --players-csv my_players.csv --year 2026

Reads the league's Transactions page (web mode, yahoo_cookie.txt), then looks
up what each player did afterward in the season players CSV that
`python main.py --season --source web` writes. If that file isn't there it
reads the weekly matchup pages itself first (slow, about 90 pages).

Writes two CSVs:

    yahoo_transactions_<year>.csv        one row per player move
    yahoo_transactions_<year>_teams.csv  one row per team

How a move is scored (details in README, "Transaction value"):

1. Stint: the weeks the player sat on the new team's roster from the week of
   the move until he left it, read from the weekly rosters in the players CSV.
2. Only started weeks count. Points he scored on the bench didn't help.
3. Value = started points minus replacement level for his position in each
   started week. Replacement level is the weekly average of the best player
   at that position who wouldn't start for any of the 12 teams (same idea as
   draft.py), so a kicker streamer and a running back are on one scale.
4. Per team:
     pickup   + value of the player you added, for you
     drop     - value the player you dropped gave the next team that started
                him (never a credit: a dropped dud just counts as 0)
     trade    + value of what you got, for you
              - value of what you sent, for them
   Each team's total is the sum of those. Trades are zero-sum: one side's
   gain is the other side's loss.
"""

import argparse
import csv
import os
import re
import statistics
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta

from draft import FLEX, STARTERS, TEAMS
from draft import replacement_levels as _season_replacement_levels
from yahoo_web import BeautifulSoup, WebLoginError, YahooWeb, _text

LEAGUE_ID_DEFAULT = "199661"
COOKIE_FILE_DEFAULT = "yahoo_cookie.txt"

PLAYER_ID_RE = re.compile(r"/players/(\d+)")
TEAM_ID_RE = re.compile(r"/f1/\d+/(\d+)/?$")
TEAM_KEY_ID_RE = re.compile(r"\.t\.(\d+)$")
PAGE_SIZE = 25


# ---------- Parsing the Transactions page ----------
#
# Layout checked against the real Bottle Drop page on 2026-12-08:
#   /f1/<league>/transactions?transactionsfilter=all&count=<offset>, 25 per page,
#   newest first, inside table.Tst-transaction-table. Each add/drop is one <tr>:
#     td 1: icons titled "Added Player" / "Dropped Player"
#     td 2: one div.Pbot-xs per player: <a href=".../players/<id>">, span.F-position
#           "Buf - RB", optional span.F-injury, h6 "Free Agent" / "Waiver" / "To Waivers"
#     td 3: a.Tst-team-name (the team making the move) and span.F-timestamp "Dec 6, 10:11 am"
#   A trade is one <tr> per player; the first has td.rowspan=<players> with span.F-trade,
#   and every row says "<player> Traded to <team>" with its own team link and time.

def _soup(html):
    return BeautifulSoup(html, "html.parser")


def _team_link(td):
    for a in td.find_all("a", href=True):
        m = TEAM_ID_RE.search(a["href"])
        if m and _text(a):
            return m.group(1), _text(a)
    return "", ""


def _player(div):
    a = div.find("a", href=PLAYER_ID_RE) or div.find("a")
    note = div.find(attrs={"data-ys-playerid": True})
    pid = note["data-ys-playerid"] if note else ""
    if not pid and a is not None:
        m = PLAYER_ID_RE.search(a.get("href", ""))
        pid = m.group(1) if m else ""
    nfl_team, _, pos = _text(div.find(class_="F-position")).partition(" - ")
    return {
        "player_id": pid,
        "player_name": _text(a),
        "nfl_team": nfl_team.strip(),
        "position": pos.split(",")[0].strip().upper(),
    }


def parse_transactions_page(html):
    """
    Returns a list of transactions, newest first:
      {"kind": "add/drop"|"trade", "when": "Dec 6, 10:11 am", "team_id", "team",
       "moves": [{"action": "add"|"drop"|"trade", "source", player fields...,
                  for trades "to_team_id", "to_team"}]}
    """
    soup = _soup(html)
    table = soup.select_one("table.Tst-transaction-table")
    if table is None:
        tables = [t for t in soup.find_all("table") if t.find(class_="F-timestamp")]
        table = tables[0] if tables else None
    if table is None:
        return []
    body = table.find("tbody") or table
    out = []
    trade_left = 0
    for tr in body.find_all("tr", recursive=False):
        tds = tr.find_all("td", recursive=False)
        ts = tr.find(class_="F-timestamp")
        if ts is None:
            continue
        when = _text(ts)
        trade_icon = tr.find(class_="F-trade")
        if trade_icon is not None or trade_left > 0:
            if trade_icon is not None:
                rowspan = int(trade_icon.find_parent("td").get("rowspan", 1) or 1)
                trade_left = rowspan
                out.append({"kind": "trade", "when": when, "team_id": "", "team": "",
                            "moves": []})
                tds = tds[1:]
            trade_left -= 1
            to_id, to_name = _team_link(tds[-1])
            move = _player(tds[0])
            move.update({"action": "trade", "source": "Trade",
                         "to_team_id": to_id, "to_team": to_name})
            out[-1]["moves"].append(move)
            continue

        if len(tds) < 3:
            continue
        team_id, team = _team_link(tds[-1])
        moves = []
        for div in tds[1].find_all("div", class_="Pbot-xs"):
            source = _text(div.find("h6"))
            # Adds say "Free Agent" or "Waiver"; drops say "To Waivers" (or "To Free Agents").
            action = "drop" if source.lower().startswith("to ") else "add"
            move = _player(div)
            move.update({"action": action, "source": source})
            moves.append(move)
        if moves:
            out.append({"kind": "add/drop", "when": when, "team_id": team_id, "team": team,
                        "moves": moves})
    return out


def fetch_transactions(yw, max_pages=200):
    txns = []
    for page in range(max_pages):
        count = page * PAGE_SIZE
        html = yw.get_html("/transactions", params={"transactionsfilter": "all", "count": count},
                           save_as=f"transactions_{count}.html")
        rows = parse_transactions_page(html)
        if not rows:
            break
        txns.extend(rows)
    # Oldest first, numbered.
    txns.reverse()
    for i, t in enumerate(txns, 1):
        t["txn_id"] = i
    return txns


# ---------- Dates and weeks ----------

def parse_when(when, season_year):
    """'Dec 6, 10:11 am' -> datetime. Jan-Jul belong to the following calendar year."""
    dt = datetime.strptime(f"{when.strip()} {season_year}", "%b %d, %I:%M %p %Y")
    if dt.month < 8:
        dt = dt.replace(year=season_year + 1)
    return dt


def week1_monday(season_year):
    """Monday night of NFL week 1: kickoff is the Thursday after Labor Day."""
    d = date(season_year, 9, 1)
    labor_day = d + timedelta(days=(0 - d.weekday()) % 7)
    return labor_day + timedelta(days=7)


def move_week(dt, season_year):
    """First fantasy week a move made at dt can count in (week runs through Monday night)."""
    first_monday = week1_monday(season_year)
    days = (dt.date() - first_monday).days
    if days <= 0:
        return 1
    return 1 + (days + 6) // 7


# ---------- Weekly rosters from the players CSV ----------

def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _pid(player_key):
    return str(player_key).rsplit(".p.", 1)[-1]


def _team_id(row):
    m = TEAM_KEY_ID_RE.search(row.get("team_key", "") or "")
    return m.group(1) if m else row.get("team_name", "")


def load_rosters(rows):
    """
    rows: players CSV rows. Returns
      weeks:  sorted weeks present
      roster: {(player_id, week): {"team_id", "team", "started", "points", "pos"}}
      names:  {team_id: team_name}
    """
    roster, names = {}, {}
    rows = list(rows)
    # A week nobody has scored in yet (the current week, early on) isn't scored.
    scored_weeks = {int(float(r["week"])) for r in rows if _f(r.get("points"))}
    for r in rows:
        week = int(float(r["week"]))
        tid = _team_id(r)
        names[tid] = r.get("team_name", tid)
        status = str(r.get("game_status", "") or "").strip().lower()
        roster[(_pid(r["player_key"]), week)] = {
            "team_id": tid,
            "team": r.get("team_name", ""),
            "started": str(r.get("was_starter", "")).strip() in ("1", "True", "true"),
            "points": _f(r.get("points")) or 0.0,
            "projected": _f(r.get("projected_points")),
            "pos": (r.get("primary_pos") or "").split(",")[0].strip().upper(),
            "bye": status.startswith("bye"),
            # Game not finished yet (kickoff time or in progress): on the roster,
            # but his points don't count until it's final.
            "pending": week not in scored_weeks or bool(
                status and not status.startswith(("final", "bye"))),
            "name": r.get("player_name", ""),
        }
    weeks = sorted({w for _, w in roster})
    return weeks, roster, names


def weekly_replacement_levels(roster, min_weeks=3):
    """
    Weekly replacement points per position: rank every rostered player by his
    average in weeks he played, fill 12 lineups (QB, 2 RB, 2 WR, TE, W/R/T, K,
    DEF), and take the average of the next few players at each position.
    """
    weeks = defaultdict(list)
    pos_of = {}
    for (pid, _), r in roster.items():
        if r["bye"] or r["pending"] or not r["pos"]:
            continue
        if r["points"] == 0 and not r["projected"]:
            continue  # didn't play (injured, inactive)
        weeks[pid].append(r["points"])
        pos_of[pid] = r["pos"]
    players = [{"position": pos_of[p], "points": statistics.mean(v)}
               for p, v in weeks.items() if len(v) >= min_weeks]

    # Index of the first non-starter at each position (reuses draft.py's flex logic).
    by_pos = defaultdict(list)
    for p in players:
        by_pos[p["position"]].append(p["points"])
    for v in by_pos.values():
        v.sort(reverse=True)
    first = _season_replacement_levels(players, TEAMS, STARTERS, FLEX)
    levels = {}
    for pos, pts in by_pos.items():
        if pos not in first:
            continue
        # The first replacement player and the next two, to smooth out one fluke.
        try:
            i = pts.index(first[pos])
        except ValueError:
            i = len(pts)
        window = pts[i:i + 3] or pts[-3:]
        levels[pos] = round(statistics.mean(window), 2)
    return levels


def stint(roster, pid, team_id, start_week, weeks, exclude_team=None):
    """
    Weeks a player spent on one team's roster from start_week on, stopping the
    first week he wasn't there (after he'd shown up). If team_id is None, use
    the first team other than exclude_team that rostered him from start_week.
    """
    out = []
    for w in weeks:
        if w < start_week:
            continue
        r = roster.get((pid, w))
        if team_id is None:
            if r is None or r["team_id"] == exclude_team:
                continue
            team_id = r["team_id"]
        if r is not None and r["team_id"] == team_id:
            out.append((w, r))
        elif out:
            break
    return team_id, out


def score_stint(rows, levels, fallback_pos):
    started = [(w, r) for w, r in rows if r["started"] and not r["pending"]]
    pts = sum(r["points"] for _, r in started)
    value = sum(r["points"] - levels.get(r["pos"] or fallback_pos, 0.0) for _, r in started)
    return {
        "first_week": rows[0][0] if rows else "",
        "last_week": rows[-1][0] if rows else "",
        "weeks_on_team": len(rows),
        "weeks_started": len(started),
        "started_points": round(pts, 2),
        "bench_points": round(sum(r["points"] for _, r in rows
                                  if not r["started"] and not r["pending"]), 2),
        "value": round(value, 2),
    }


# ---------- Scoring transactions ----------

def score_transactions(txns, roster, weeks, levels, names, season_year):
    """One output row per player per team affected."""
    out = []
    for t in txns:
        dt = parse_when(t["when"], season_year)
        wk = move_week(dt, season_year)
        base = {"txn_id": t["txn_id"], "date": dt.strftime("%Y-%m-%d %H:%M"), "week": wk}

        if t["kind"] == "trade":
            receivers = {m["to_team_id"] for m in t["moves"]}
            for m in t["moves"]:
                pid, to = m["player_id"], m["to_team_id"]
                # Who sent him: the team that had him the week before (the page
                # only shows where each player went), else the other team in a
                # two-team trade.
                prev = [roster.get((pid, w)) for w in weeks if w < wk]
                prev = [r for r in prev if r is not None]
                frm = prev[-1]["team_id"] if prev else ""
                if not frm or frm == to:
                    others = receivers - {to}
                    frm = next(iter(others)) if len(others) == 1 else ""
                _, rows = stint(roster, pid, to, wk, weeks)
                s = score_stint(rows, levels, m["position"])
                common = {**base, **_player_cols(m), **s, "source": "Trade"}
                out.append({**common, "type": "trade_in", "team_id": to,
                            "team": names.get(to, m["to_team"]),
                            "other_team": names.get(frm, ""),
                            "value_for_team": s["value"]})
                if frm:
                    out.append({**common, "type": "trade_out", "team_id": frm,
                                "team": names.get(frm, ""),
                                "other_team": names.get(to, m["to_team"]),
                                "value_for_team": -s["value"]})
            continue

        tid = t["team_id"]
        for m in t["moves"]:
            pid = m["player_id"]
            if m["action"] == "add":
                _, rows = stint(roster, pid, tid, wk, weeks)
                s = score_stint(rows, levels, m["position"])
                out.append({**base, **_player_cols(m), **s, "type": "add", "team_id": tid,
                            "team": names.get(tid, t["team"]), "source": m["source"],
                            "other_team": "", "value_for_team": s["value"]})
            else:
                # A drop takes effect the week of the move; whoever rosters him next
                # (not this team picking him back up) is "who got him".
                other, rows = stint(roster, pid, None, wk, weeks, exclude_team=tid)
                s = score_stint(rows, levels, m["position"])
                out.append({**base, **_player_cols(m), **s, "type": "drop", "team_id": tid,
                            "team": names.get(tid, t["team"]), "source": m["source"],
                            "other_team": names.get(other, "") if rows else "",
                            "value_for_team": -max(0.0, s["value"])})
    return out


def _player_cols(m):
    return {"player_name": m["player_name"], "position": m["position"],
            "nfl_team": m["nfl_team"], "player_id": m["player_id"]}


def summarize_teams(moves, names):
    teams = {tid: {"team_id": tid, "team": n} for tid, n in names.items()}
    for m in moves:
        teams.setdefault(m["team_id"], {"team_id": m["team_id"], "team": m["team"]})
    rows = []
    for tid, t in teams.items():
        mine = [m for m in moves if m["team_id"] == tid]
        adds = [m for m in mine if m["type"] == "add"]
        drops = [m for m in mine if m["type"] == "drop"]
        trades = [m for m in mine if m["type"].startswith("trade")]
        best = max(adds + trades, key=lambda m: m["value_for_team"], default=None)
        worst = min(mine, key=lambda m: m["value_for_team"], default=None)
        rows.append({
            "team": t["team"],
            "total_value": round(sum(m["value_for_team"] for m in mine), 1),
            "pickup_value": round(sum(m["value_for_team"] for m in adds), 1),
            "drop_cost": round(sum(m["value_for_team"] for m in drops), 1),
            "trade_value": round(sum(m["value_for_team"] for m in trades), 1),
            "transactions": len({m["txn_id"] for m in mine}),
            "adds": len(adds),
            "drops": len(drops),
            "trades": len({m["txn_id"] for m in trades}),
            "pickup_started_points": round(sum(m["started_points"] for m in adds), 1),
            "pickup_weeks_started": sum(m["weeks_started"] for m in adds),
            "best_move": _describe(best) if best and best["value_for_team"] > 0 else "",
            "worst_move": _describe(worst) if worst and worst["value_for_team"] < 0 else "",
        })
    rows.sort(key=lambda r: -r["total_value"])
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


def _describe(m):
    if m is None:
        return ""
    verb = {"add": "added", "drop": "dropped", "trade_in": "got", "trade_out": "traded"}[m["type"]]
    extra = f", to {m['other_team']}" if m["type"] in ("drop", "trade_out") and m["other_team"] else ""
    return (f"{verb} {m['player_name']} wk{m['week']} ({m['weeks_started']} starts, "
            f"{m['started_points']:g} pts{extra}, {m['value_for_team']:+.0f})")


# ---------- Output ----------

MOVE_FIELDS = ["txn_id", "date", "week", "team", "type", "player_name", "position", "nfl_team",
               "source", "other_team", "first_week", "last_week", "weeks_on_team",
               "weeks_started", "started_points", "bench_points", "value", "value_for_team",
               "player_id"]
TEAM_FIELDS = ["rank", "team", "total_value", "pickup_value", "drop_cost", "trade_value",
               "transactions", "adds", "drops", "trades", "pickup_started_points",
               "pickup_weeks_started", "best_move", "worst_move"]


def write_csv(rows, fields, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def print_summary(teams, moves, levels, weeks):
    print(f"\nWeeks {weeks[0]}-{weeks[-1]}. Weekly replacement level: " +
          ", ".join(f"{p} {levels[p]:g}" for p in ("QB", "RB", "WR", "TE", "K", "DEF")
                    if p in levels))
    print(f"\n{'#':>2}  {'Total':>7} {'Pickups':>8} {'Drops':>7} {'Trades':>7}  {'Team':<30} Best move")
    for r in teams:
        print(f"{r['rank']:>2}  {r['total_value']:>7.1f} {r['pickup_value']:>8.1f} "
              f"{r['drop_cost']:>7.1f} {r['trade_value']:>7.1f}  {r['team'][:30]:<30} {r['best_move']}")
    top = sorted((m for m in moves if m["type"] == "add"), key=lambda m: -m["value"])[:10]
    print("\nBest pickups:")
    for m in top:
        print(f"  {m['value']:+7.1f}  {m['player_name']} ({m['position']}) by {m['team']}, "
              f"wk{m['week']}, {m['weeks_started']} starts, {m['started_points']:g} pts")


def default_year():
    today = date.today()
    return today.year if today.month >= 8 else today.year - 1


def build_players_csv(yw, path):
    """No players CSV yet: read every played week's matchups (same as main.py --season)."""
    import main as main_mod
    from yahoo_web import WebSource
    src = WebSource(yw)
    rows = []
    for week in src.season_weeks():
        print(f"Week {week}")
        rows.extend(src.export_week(week)[1])
    main_mod.write_players_csv(rows, path)
    print(f"Wrote {len(rows)} rows to {path}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Rate each team's pickups, drops and trades")
    ap.add_argument("--league-id", default=LEAGUE_ID_DEFAULT)
    ap.add_argument("--cookie-file", default=COOKIE_FILE_DEFAULT)
    ap.add_argument("--year", type=int, default=default_year())
    ap.add_argument("--players-csv", default=None,
                    help="Season players CSV from main.py (default yahoo_season_<league>_players.csv)")
    ap.add_argument("--moves-out", default=None)
    ap.add_argument("--teams-out", default=None)
    ap.add_argument("--save-html", nargs="?", const="web_pages", default=None, metavar="DIR")
    ap.add_argument("--delay", type=float, default=1.5)
    args = ap.parse_args(argv)

    players_csv = args.players_csv or f"yahoo_season_{args.league_id}_players.csv"
    try:
        yw = YahooWeb(args.league_id, args.cookie_file, save_html_dir=args.save_html, year=args.year,
                      delay=max(1.0, args.delay))
        if not os.path.exists(players_csv):
            print(f"No {players_csv} yet, reading the season's matchups first...")
            build_players_csv(yw, players_csv)
        print("Reading transactions...")
        txns = fetch_transactions(yw)
    except WebLoginError as e:
        raise SystemExit(f"Error: {e}")
    print(f"  {len(txns)} transactions ({sum(t['kind'] == 'trade' for t in txns)} trades)")

    with open(players_csv, newline="", encoding="utf-8") as f:
        weeks, roster, names = load_rosters(csv.DictReader(f))
    if not weeks:
        raise SystemExit(f"Error: {players_csv} has no weekly rosters with points, so there's nothing to "
                         "score the moves against. Pull the season's matchups first (python main.py "
                         "--season --source web), and check that its players CSV has points in it.")
    levels = weekly_replacement_levels(roster)
    moves = score_transactions(txns, roster, weeks, levels, names, args.year)
    teams = summarize_teams(moves, names)

    moves_out = args.moves_out or f"yahoo_transactions_{args.year}.csv"
    teams_out = args.teams_out or f"yahoo_transactions_{args.year}_teams.csv"
    write_csv(moves, MOVE_FIELDS, moves_out)
    write_csv(teams, TEAM_FIELDS, teams_out)
    print_summary(teams, moves, levels, weeks)
    print(f"\nWrote {len(moves)} rows to {moves_out}")
    print(f"Wrote {len(teams)} rows to {teams_out}")


if __name__ == "__main__":
    sys.exit(main())
