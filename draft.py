"""
Grade every manager's draft.

    python draft.py                 # current season, web mode (uses yahoo_cookie.txt)
    python draft.py --year 2026 --include-keepers

Reads the league's Draft Results page and each player's season fantasy points
from the league's Players page, then scores every pick and rolls it up to a
grade per team. Writes two CSVs:

    yahoo_draft_<year>_picks.csv   one row per pick
    yahoo_draft_<year>_grades.csv  one row per team

How a pick is scored (details in README, "Draft grades"):

1. Season points: what the player has scored all season, whoever rostered him.
   That measures the pick itself, not later trades, drops or lineup choices.
2. Value over replacement (VOR): points minus what a free-agent level player
   at the same position scored. Replacement level comes from the league's
   starting lineup (12 teams x QB, 2 RB, 2 WR, TE, W/R/T, K, DEF), so a
   200-point kicker isn't worth the same as a 200-point running back.
3. Expected VOR at each pick: sort every drafted player's VOR from best to
   worst; the Nth pick "should" have returned the Nth best VOR in this draft.
4. Surplus = VOR - expected VOR. Positive means the pick beat its draft slot.
5. Team score = sum of its picks' surplus. Keepers are listed but left out of
   the score unless --include-keepers, because they weren't picked on draft day.
   The letter grade comes from how far each team's score sits from the league
   average (in standard deviations).
"""

import argparse
import csv
import re
import statistics
import sys
from datetime import date

from yahoo_web import BeautifulSoup, WebLoginError, YahooWeb, _num, _text

LEAGUE_ID_DEFAULT = "199661"
COOKIE_FILE_DEFAULT = "yahoo_cookie.txt"

# Bottle Drop starting lineup (Settings > Roster Positions):
# QB, WR, WR, RB, RB, TE, W/R/T, K, DEF, 7 BN, 1 IR
STARTERS = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "K": 1, "DEF": 1}
FLEX = {"W/R/T": (1, ("RB", "WR", "TE"))}
TEAMS = 12

GRADE_CUTOFFS = [  # (minimum z-score, letter)
    (1.5, "A+"), (1.0, "A"), (0.6, "A-"), (0.25, "B+"), (-0.25, "B"),
    (-0.6, "B-"), (-1.0, "C+"), (-1.5, "C"), (float("-inf"), "D"),
]

PLAYER_ID_RE = re.compile(r"/players/(\d+)")
TEAM_POS_RE = re.compile(r"\(\s*([A-Za-z]+)\s*-\s*([A-Za-z/,]+)\s*\)")


# ---------- Parsing ----------

def _soup(html):
    return BeautifulSoup(html, "html.parser")


def parse_draft_results(html):
    """
    Draft Results page (drafttab=round): one table per round, rows are
    "<pick in round>. | <player> (<NFL> - <POS>) | <fantasy team>".
    Defenses link to a team page instead of a player id.
    Returns a list of dicts in draft order.
    """
    soup = _soup(html)
    root = soup.select_one("#drafttables") or soup
    picks = []
    for table in root.find_all("table"):
        th = table.find("th")
        m = re.search(r"Round\s+(\d+)", _text(th))
        if not m:
            continue
        rnd = int(m.group(1))
        body = table.find("tbody") or table
        for tr in body.find_all("tr"):
            tds = tr.find_all("td", recursive=False)
            if len(tds) < 3:
                continue
            a = tds[1].find("a")
            if a is None:
                continue
            pid = PLAYER_ID_RE.search(a.get("href", ""))
            tp = TEAM_POS_RE.search(_text(tds[1]))
            nfl_team, pos = (tp.group(1), tp.group(2).split(",")[0]) if tp else ("", "")
            team = tds[2].get("title") or _text(tds[2])
            pick_in_round = int(re.sub(r"\D", "", _text(tds[0])) or 0)
            picks.append({
                "round": rnd,
                "round_pick": pick_in_round,
                "player_id": pid.group(1) if pid else "",
                "player_name": _text(a),
                "nfl_team": nfl_team,
                "position": pos.upper(),
                "fantasy_team": team,
                "is_keeper": 1 if tds[1].find(title=re.compile("keeper", re.I)) else 0,
            })
    picks.sort(key=lambda p: (p["round"], p["round_pick"]))
    for i, p in enumerate(picks, 1):
        p["overall_pick"] = i
    return picks


def parse_players_page(html):
    """
    Players page (players?status=ALL&pos=..&stat1=S_S_<year>&sort=PTS).
    Returns [{player_id, player_name, nfl_team, position, games, points}].
    Columns are found by header title so it works for offense, K and DEF.
    """
    soup = _soup(html)
    table = soup.select_one("#players-table table")
    if table is None:
        return []
    head = table.find("thead")
    header_rows = head.find_all("tr") if head else []
    ths = header_rows[-1].find_all("th") if header_rows else []
    titles = [th.get("title", "") for th in ths]
    try:
        pts_i = titles.index("Fantasy Points")
    except ValueError:
        pts_i = next((i for i, th in enumerate(ths) if "pts" in (th.get("class") or [])), None)
    gp_i = titles.index("Games Played") if "Games Played" in titles else None

    out = []
    body = table.find("tbody") or table
    for tr in body.find_all("tr", recursive=False):
        tds = tr.find_all("td", recursive=False)
        a = tr.select_one("a.name[data-ys-playerid]")
        if a is None or pts_i is None or pts_i >= len(tds):
            continue
        span = tr.select_one(".ysf-player-name span.D-b .Fz-xxs")
        nfl_team, _, pos = _text(span).partition(" - ")
        gp = _text(tds[gp_i]) if gp_i is not None and gp_i < len(tds) else ""
        out.append({
            "player_id": a["data-ys-playerid"],
            "player_name": a.get("title") or _text(a),
            "nfl_team": nfl_team.strip(),
            "position": pos.split(",")[0].strip().upper(),
            "games": int(gp) if gp.isdigit() else 0,
            "points": _num(_text(tds[pts_i])) or 0.0,
        })
    return out


# ---------- Fetching ----------

def fetch_draft(yw):
    html = yw.get_html("/draftresults", params={"drafttab": "round"}, save_as="draftresults.html")
    picks = parse_draft_results(html)
    if not picks:
        raise SystemExit("No picks found on the Draft Results page. Rerun with --save-html "
                         "and send the web_pages folder.")
    return picks


def _player_key(p):
    # Defenses have no player id on the draft page, so match them by NFL team.
    if p["position"] == "DEF":
        return ("DEF", p["nfl_team"].upper())
    return p["player_id"]


def fetch_season_points(yw, year, picks, max_pages=40):
    """
    Season points for the top players at every position, paging down each
    list until every drafted player is found or the points hit zero.
    """
    wanted = {"O": set(), "K": set(), "DEF": set()}
    for p in picks:
        group = p["position"] if p["position"] in ("K", "DEF") else "O"
        wanted[group].add(_player_key(p))

    players = {}
    for group in ("O", "K", "DEF"):
        min_rows = 450 if group == "O" else 50  # enough to set replacement level
        count = 0
        for page in range(max_pages):
            params = {"status": "ALL", "pos": group, "cut_type": 9, "stat1": f"S_S_{year}",
                      "myteam": 0, "sort": "PTS", "sdir": 1, "count": count}
            html = yw.get_html("/players", params=params,
                               save_as=f"players_{group}_{count}.html")
            rows = parse_players_page(html)
            if not rows:
                break
            for r in rows:
                players.setdefault(_player_key(r), r)
            count += len(rows)
            missing = wanted[group] - players.keys()
            if not missing and count >= min_rows:
                break
            if rows[-1]["points"] <= 0:
                break  # sorted by points: everyone further down scored nothing
        print(f"  {group}: {count} players read")
    return players


# ---------- Scoring ----------

def replacement_levels(players, teams=TEAMS, starters=STARTERS, flex=FLEX):
    """
    Points of the best player at each position who would NOT start on any
    team if every team filled its lineup from the season's top scorers.
    """
    by_pos = {}
    for p in players:
        by_pos.setdefault(p["position"], []).append(p["points"])
    for pts in by_pos.values():
        pts.sort(reverse=True)

    used = {pos: n * teams for pos, n in starters.items()}
    for n, eligible in flex.values():
        for _ in range(n * teams):
            best = max(eligible, key=lambda pos: (by_pos.get(pos, [])[used.get(pos, 0):] or [float("-inf")])[0])
            used[best] = used.get(best, 0) + 1

    levels = {}
    for pos, pts in by_pos.items():
        i = used.get(pos, 0)
        levels[pos] = pts[i] if i < len(pts) else 0.0
    return levels


def decreasing_fit(values):
    """
    Best non-increasing step curve through values (isotonic regression,
    pool-adjacent-violators). Used as "what a pick in this slot typically
    returned in this draft": early picks are expected to return more.
    """
    blocks = []  # [sum, count]
    for v in values:
        blocks.append([v, 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] < blocks[-1][0] / blocks[-1][1]:
            s, n = blocks.pop()
            blocks[-1][0] += s
            blocks[-1][1] += n
    out = []
    for s, n in blocks:
        out.extend([s / n] * n)
    return out


def score_picks(picks, points_by_key, levels):
    for p in picks:
        info = points_by_key.get(_player_key(p))
        p["season_points"] = round(info["points"], 2) if info else 0.0
        p["games"] = info["games"] if info else 0
        p["replacement_points"] = round(levels.get(p["position"], 0.0), 2)
        p["vor"] = round(p["season_points"] - p["replacement_points"], 2)
        # A bust can be cut for a waiver-wire player, so a pick is never worth
        # less than replacement level.
        p["value"] = max(0.0, p["vor"])

    in_order = sorted(picks, key=lambda p: p["overall_pick"])
    for p, exp in zip(in_order, decreasing_fit([p["value"] for p in in_order])):
        p["expected_value"] = round(exp, 2)
        p["surplus"] = round(p["value"] - exp, 2)

    ranked = sorted(picks, key=lambda p: (-p["value"], -p["vor"], p["overall_pick"]))
    for i, p in enumerate(ranked, 1):
        p["value_rank"] = i
    for p in picks:
        p["picks_gained"] = p["overall_pick"] - p["value_rank"]
        p["verdict"] = _verdict(p["surplus"])

    pos_rank = {}
    for p in sorted(picks, key=lambda p: -p["season_points"]):
        pos_rank[p["position"]] = pos_rank.get(p["position"], 0) + 1
        p["pos_rank_among_drafted"] = f"{p['position']}{pos_rank[p['position']]}"
    return picks


def _verdict(surplus):
    if surplus >= 75:
        return "steal"
    if surplus >= 25:
        return "good"
    if surplus <= -75:
        return "bust"
    if surplus <= -25:
        return "reach"
    return "fair"


def _letter(z):
    for cutoff, letter in GRADE_CUTOFFS:
        if z >= cutoff:
            return letter
    return "D"


def grade_teams(picks, include_keepers=False):
    teams = {}
    for p in picks:
        t = teams.setdefault(p["fantasy_team"], {"team": p["fantasy_team"], "picks": []})
        t["picks"].append(p)

    rows = []
    for t in teams.values():
        graded = [p for p in t["picks"] if include_keepers or not p["is_keeper"]]
        keepers = [p for p in t["picks"] if p["is_keeper"]]
        best = max(graded, key=lambda p: p["surplus"]) if graded else None
        worst = min(graded, key=lambda p: p["surplus"]) if graded else None
        top9 = sorted(graded, key=lambda p: -p["value"])[:9]
        rows.append({
            "team": t["team"],
            "draft_score": round(sum(p["surplus"] for p in graded), 1),
            "picks_graded": len(graded),
            "keepers": len(keepers),
            "keeper_surplus": round(sum(p["surplus"] for p in keepers), 1),
            "season_points_drafted": round(sum(p["season_points"] for p in graded), 1),
            "top9_value": round(sum(p["value"] for p in top9), 1),
            "steals": sum(p["verdict"] == "steal" for p in graded),
            "busts": sum(p["verdict"] == "bust" for p in graded),
            "best_pick": _describe(best),
            "worst_pick": _describe(worst),
        })

    scores = [r["draft_score"] for r in rows]
    mean = statistics.mean(scores)
    sd = statistics.pstdev(scores) or 1.0
    for r in rows:
        r["z"] = round((r["draft_score"] - mean) / sd, 2)
        r["grade"] = _letter(r["z"])
    rows.sort(key=lambda r: -r["draft_score"])
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


def _describe(p):
    if p is None:
        return ""
    return (f"{p['player_name']} (R{p['round']}.{p['round_pick']:02d}, "
            f"{p['season_points']:g} pts, {p['surplus']:+.0f})")


# ---------- Output ----------

PICK_FIELDS = ["overall_pick", "round", "round_pick", "fantasy_team", "player_name", "position",
               "nfl_team", "is_keeper", "games", "season_points", "pos_rank_among_drafted",
               "replacement_points", "vor", "value", "value_rank", "expected_value", "surplus",
               "picks_gained", "verdict", "player_id"]
GRADE_FIELDS = ["rank", "team", "grade", "draft_score", "z", "picks_graded", "steals", "busts",
                "season_points_drafted", "top9_value", "keepers", "keeper_surplus",
                "best_pick", "worst_pick"]


def write_csv(rows, fields, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def print_grades(grades, levels):
    print("\nReplacement level (season points): " +
          ", ".join(f"{pos} {levels[pos]:g}" for pos in ("QB", "RB", "WR", "TE", "K", "DEF")
                    if pos in levels))
    print(f"\n{'#':>2}  {'Grade':<5} {'Score':>7}  {'Team':<32} Best pick")
    for r in grades:
        print(f"{r['rank']:>2}  {r['grade']:<5} {r['draft_score']:>7.1f}  {r['team'][:32]:<32} "
              f"{r['best_pick']}")


def default_year():
    today = date.today()
    return today.year if today.month >= 8 else today.year - 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Grade each team's draft from Yahoo's league pages")
    ap.add_argument("--league-id", default=LEAGUE_ID_DEFAULT)
    ap.add_argument("--cookie-file", default=COOKIE_FILE_DEFAULT)
    ap.add_argument("--year", type=int, default=default_year(),
                    help="Season whose points to use (default: this season)")
    ap.add_argument("--include-keepers", action="store_true",
                    help="Count keepers in each team's draft score")
    ap.add_argument("--picks-out", default=None)
    ap.add_argument("--grades-out", default=None)
    ap.add_argument("--save-html", nargs="?", const="web_pages", default=None, metavar="DIR")
    ap.add_argument("--delay", type=float, default=1.5)
    args = ap.parse_args(argv)

    try:
        yw = YahooWeb(args.league_id, args.cookie_file, save_html_dir=args.save_html, year=args.year,
                      delay=max(1.0, args.delay))
        print("Reading draft results...")
        picks = fetch_draft(yw)
        print(f"  {len(picks)} picks, {len({p['fantasy_team'] for p in picks})} teams")
        print(f"Reading {args.year} season points...")
        players = fetch_season_points(yw, args.year, picks)
    except WebLoginError as e:
        raise SystemExit(f"Error: {e}")

    missing = [p["player_name"] for p in picks if _player_key(p) not in players]
    if missing:
        print(f"  No season points found for {len(missing)} drafted players (counted as 0): "
              + ", ".join(missing))

    levels = replacement_levels(players.values())
    score_picks(picks, players, levels)
    grades = grade_teams(picks, include_keepers=args.include_keepers)

    picks_out = args.picks_out or f"yahoo_draft_{args.year}_picks.csv"
    grades_out = args.grades_out or f"yahoo_draft_{args.year}_grades.csv"
    write_csv(picks, PICK_FIELDS, picks_out)
    write_csv(grades, GRADE_FIELDS, grades_out)
    print_grades(grades, levels)
    print(f"\nWrote {len(picks)} rows to {picks_out}")
    print(f"Wrote {len(grades)} rows to {grades_out}")


if __name__ == "__main__":
    sys.exit(main())
