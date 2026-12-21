"""
Which teams lost the most to injury.

Yahoo's league pages only show each player's injury tag as of today, so a past
week's IR/O tag can't be read back from them. So for every rostered player who
didn't play in a week his NFL team played (scored 0 or nothing, and Yahoo
projected 0 or he sat in an IR slot), we look up why, using the NFL's own
weekly roster status and injury report (nflverse data, see nfl_status.py):

  injury        on the reserve list (IR, PUP, NFI) or on that week's injury
                report (Out, Doubtful, or Questionable and then sat)
  not injury    active or inactive but not on the injury report (backup who
                didn't get in, healthy scratch), suspended, or cut

If that data can't be downloaded, or a player can't be matched, it falls back
to an estimate: the absence counts as an injury if he sat in an IR slot, or he
had already played earlier in the season (so a backup who hasn't played yet
isn't counted).

Each injured week is valued at the player's own average in the weeks he did
play this season (his "healthy average"), so losing a stud costs more than
losing a backup. Points lost are split into:

  regulars_points_lost  injured weeks of "regulars": players the team started
                        in at least half the weeks he played for them.
                        This is the headline number used for the ranking.
  all_points_lost       every rostered player's injured weeks, bench included.
  dead_lineup_spots     times a team left an injured player in its starting
                        lineup (those zeros counted against the score directly).

Run on its own against a players CSV you already exported:

    python injuries.py yahoo_season_199661_players.csv
"""

import csv
import sys
from collections import defaultdict

INJURY_FIELDS = [
    "rank",
    "team_name",
    "regulars_points_lost",
    "regulars_weeks_missed",
    "all_points_lost",
    "all_weeks_missed",
    "dead_lineup_spots",
    "ir_slot_weeks",
    "injured_now",
    "biggest_losses",
    "regulars_net_points_lost",
    "wins_lost_to_injury",
    "games_lost_to_injury",
]

INJURED_NOW_TAGS = {"IR", "IR-R", "IR-NFI", "PUP", "PUP-R", "O", "D", "NA", "SUSP"}
SKIP_SLOTS = {"BN", "IR", "IL", ""}


def _f(x):
    if x is None or x == "":
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _i(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return 0


def _player_id(r):
    return r.get("player_key") or r.get("player_name")


def _no_game_weeks(rows):
    """{(week, nfl_team)} where the player's NFL team had no finished game.

    Uses Yahoo's game status when the page gave one: "Final ..." means played,
    "Bye" or a kickoff time ("Thu 8:15 pm vs Min") means not (yet). Without it
    (API mode, older CSVs) a team counts as not playing if none of its rostered
    players had a projection or a score that week."""
    played, seen = set(), set()
    for r in rows:
        key = (_i(r["week"]), r.get("nfl_team") or "")
        seen.add(key)
        status = (r.get("game_status") or "").strip().lower()
        if status:
            if status.startswith("final"):
                played.add(key)
        elif (_f(r.get("projected_points")) or 0) != 0 or (_f(r.get("points")) or 0) != 0:
            played.add(key)
    return seen - played


def fill_player_details(rows, nfl=None):
    """Fill a blank primary_pos or nfl_team from the NFL rosters. Older seasons' matchup pages
    don't print "GB - QB" under each player, so bench and flex players come out without a
    position, and players on a bye without a team. Returns how many rows it filled."""
    if nfl is None or not hasattr(nfl, "player_info"):
        return 0
    yahoo_style = {}  # "CHI" -> "Chi": match how the pages write the rest of the teams
    for r in rows:
        if r.get("nfl_team"):
            yahoo_style.setdefault(r["nfl_team"].upper(), r["nfl_team"])
    filled = 0
    for r in rows:
        if r.get("primary_pos") and r.get("nfl_team"):
            continue
        pos, team = nfl.player_info(r.get("player_key") or r.get("player_id"), _i(r["week"]))
        changed = False
        if not r.get("primary_pos") and pos:
            r["primary_pos"], changed = pos, True
        if not r.get("nfl_team") and team:
            r["nfl_team"], changed = yahoo_style.get(team, team), True
        filled += changed
    return filled


def mark_missed_games(rows, nfl=None):
    """Add to each player row, in place:
      missed_game     1 = out injured that week, else 0
      absence_reason  why he didn't play, when he didn't
      was_injured     1 = on IR or the injury report that week (even if he
                      played), 0 = not, blank = no NFL data for him that week
      injury_status   e.g. "IR" or "Questionable (Hamstring)"
    nfl is an nfl_status.NflStatus, or None to estimate. Also fills a blank
    primary_pos / nfl_team from the NFL rosters (fill_player_details)."""
    fill_player_details(rows, nfl)
    no_game = _no_game_weeks(rows)
    first_played = {}
    for r in rows:
        r["missed_game"], r["absence_reason"] = 0, ""
        week = _i(r["week"])
        if (week, r.get("nfl_team") or "") in no_game:
            continue
        pts = _f(r.get("points"))
        proj = _f(r.get("projected_points"))
        if not pts and (proj == 0 or r.get("roster_slot") == "IR"):
            r["missed_game"] = None  # didn't play; reason decided below
        elif pts is not None:
            pid = _player_id(r)
            first_played[pid] = min(week, first_played.get(pid, week))
    for r in rows:
        if r["missed_game"] is not None:
            continue
        hurt, reason = (None, "")
        if nfl is not None:
            hurt, reason = nfl.absence(r.get("player_key"), r.get("player_name"),
                                       r.get("primary_pos"), r.get("nfl_team"), _i(r["week"]))
        if hurt is None:  # no NFL data for him that week: estimate
            first = first_played.get(_player_id(r))
            hurt = r.get("roster_slot") == "IR" or (first is not None and _i(r["week"]) > first)
            reason = "estimated: " + ("out" if hurt else "had not played yet")
        r["missed_game"] = 1 if hurt else 0
        r["absence_reason"] = reason
    for r in rows:
        injured, label = (None, "")
        if nfl is not None:
            injured, label = nfl.injury_status(r.get("player_key"), r.get("player_name"),
                                               r.get("primary_pos"), r.get("nfl_team"), _i(r["week"]))
        if r["missed_game"]:
            injured = True
            label = label or r["absence_reason"]
        r["was_injured"] = "" if injured is None else (1 if injured else 0)
        r["injury_status"] = label
    return rows


def summarize(rows, nfl=None):
    """Return one dict per team (see INJURY_FIELDS), worst-hit team first.
    Also fills missed_game / absence_reason on each row (see mark_missed_games)."""
    rows = mark_missed_games(list(rows), nfl)
    no_game = _no_game_weeks(rows)

    # Healthy average: points per game in weeks the player actually played
    # (an injury week or a week he sat for another reason doesn't count).
    played_pts = defaultdict(list)
    for r in rows:
        if r["absence_reason"] or (_i(r["week"]), r.get("nfl_team") or "") in no_game:
            continue
        if _f(r.get("points")) is not None:
            played_pts[_player_id(r)].append(_f(r["points"]))
    healthy_avg = {p: sum(v) / len(v) for p, v in played_pts.items() if v}

    # Regular = started in at least half the weeks he played for this team.
    avail = defaultdict(int)
    started = defaultdict(int)
    for r in rows:
        if r["absence_reason"] or (_i(r["week"]), r.get("nfl_team") or "") in no_game:
            continue
        k = (r["team_name"], _player_id(r))
        avail[k] += 1
        started[k] += 1 if _starter(r) else 0

    levels = replacement_levels(rows)
    net_by_week = defaultdict(float)   # (team, week) -> regulars' net loss that week

    teams = defaultdict(lambda: {
        "regulars_points_lost": 0.0, "regulars_weeks_missed": 0,
        "all_points_lost": 0.0, "all_weeks_missed": 0,
        "dead_lineup_spots": 0, "ir_slot_weeks": 0,
        "_by_player": defaultdict(lambda: [0, 0.0]), "_latest": {},
    })
    for r in rows:
        t = teams[r["team_name"]]
        pid = _player_id(r)
        week = _i(r["week"])
        if r.get("roster_slot") == "IR":
            t["ir_slot_weeks"] += 1
        prev = t["_latest"].get(pid)
        if prev is None or week >= prev[0]:
            t["_latest"][pid] = (week, r)
        if not r["missed_game"]:
            continue
        value = healthy_avg.get(pid, 0.0)
        t["all_weeks_missed"] += 1
        t["all_points_lost"] += value
        if _starter(r):
            t["dead_lineup_spots"] += 1
        k = (r["team_name"], pid)
        if avail[k] and started[k] * 2 >= avail[k]:
            t["regulars_weeks_missed"] += 1
            t["regulars_points_lost"] += value
            pos = (r.get("primary_pos") or "").split(",")[0].strip().upper()
            net_by_week[(r["team_name"], week)] += max(0.0, value - levels.get(pos, 0.0))
            entry = t["_by_player"][r["player_name"]]
            entry[0] += 1
            entry[1] += value

    swung = games_lost_to_injury(rows, net_by_week)
    last_week = max((_i(r["week"]) for r in rows), default=0)  # for injured_now
    out = []
    for name, t in teams.items():
        top = sorted(t["_by_player"].items(), key=lambda kv: -kv[1][1])[:3]
        injured_now = sorted(
            r["player_name"] for week, r in t["_latest"].values()
            if week == last_week and _tag(r) in INJURED_NOW_TAGS
        )
        out.append({
            "team_name": name,
            "regulars_points_lost": round(t["regulars_points_lost"], 1),
            "regulars_weeks_missed": t["regulars_weeks_missed"],
            "all_points_lost": round(t["all_points_lost"], 1),
            "all_weeks_missed": t["all_weeks_missed"],
            "dead_lineup_spots": t["dead_lineup_spots"],
            "ir_slot_weeks": t["ir_slot_weeks"],
            "injured_now": ", ".join(injured_now),
            "biggest_losses": "; ".join(
                f"{p} ({n} wk{'s' if n != 1 else ''}, {v:.1f} pts)" for p, (n, v) in top
            ),
            "regulars_net_points_lost": round(sum(v for (tm, _w), v in net_by_week.items() if tm == name), 1),
            "wins_lost_to_injury": len(swung.get(name, [])),
            "games_lost_to_injury": "; ".join(swung.get(name, [])),
        })
    out.sort(key=lambda t: (-t["regulars_points_lost"], -t["all_points_lost"], t["team_name"]))
    for i, t in enumerate(out, 1):
        t["rank"] = i
    return out


def replacement_levels(rows):
    """Weekly replacement-level points per position (same as transactions.py),
    or {} if they can't be worked out (then net loss = gross loss)."""
    try:
        from transactions import load_rosters, weekly_replacement_levels
        rows = [r for r in rows if r.get("player_key")]
        return weekly_replacement_levels(load_rosters(rows)[1]) if rows else {}
    except Exception:  # odd/partial CSV: fall back to gross
        return {}


def games_lost_to_injury(rows, net_by_week):
    """{team: ["Wk 3 vs X (L 88.1-94.0, -12.3 net)", ...]}: losses that the
    regulars' net injury loss that week would have turned into wins."""
    score = defaultdict(float)
    opp = {}
    for r in rows:
        k = (r["team_name"], _i(r["week"]))
        if r.get("opponent_name"):
            opp[k] = r["opponent_name"]
        if _starter(r):
            score[k] += _f(r.get("points")) or 0.0
    out = defaultdict(list)
    for (team, week), net in sorted(net_by_week.items(), key=lambda kv: kv[0][1]):
        o = opp.get((team, week))
        if not o or (o, week) not in score:
            continue
        mine, theirs = score[(team, week)], score[(o, week)]
        if mine < theirs < mine + net:
            out[team].append(f"Wk {week} vs {o} (L {mine:.1f}-{theirs:.1f}, {net:.1f} net lost)")
    return out


def _starter(r):
    if r.get("was_starter") not in (None, ""):
        return _i(r["was_starter"]) == 1
    if r.get("is_starter") not in (None, ""):
        return _i(r["is_starter"]) == 1
    return (r.get("roster_slot") or "") not in SKIP_SLOTS


def _tag(r):
    """Today's Yahoo injury tag, normalised (e.g. 'Questionable' -> 'Q')."""
    s = (r.get("status_now") or "").strip().upper()
    return {"QUESTIONABLE": "Q", "DOUBTFUL": "D", "OUT": "O"}.get(s, s)


def load_nfl_status(season=None):
    """NFL weekly roster/injury data, or None (with a note) if it can't be fetched."""
    from nfl_status import NflStatus, current_season
    season = season or current_season()
    try:
        return NflStatus.load(season)
    except Exception as e:  # network down, file not published yet, ...
        print(f"Note: couldn't get NFL injury reports for {season} ({e}); "
              "estimating injuries from Yahoo points and projections instead.")
        return None


def write_injuries_csv(team_rows, out_path: str):
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=INJURY_FIELDS)
        w.writeheader()
        for t in team_rows:
            w.writerow({k: t.get(k) for k in INJURY_FIELDS})


def print_table(team_rows):
    print("\nPoints lost to injury (regulars' injured weeks x their healthy average):")
    width = max((len(t["team_name"]) for t in team_rows), default=4)
    print(f"  {'#':>2}  {'Team':<{width}}  {'Pts lost':>8}  {'Wks':>4}  {'Dead starts':>11}")
    for t in team_rows:
        print(f"  {t['rank']:>2}  {t['team_name']:<{width}}  {t['regulars_points_lost']:>8.1f}"
              f"  {t['regulars_weeks_missed']:>4}  {t['dead_lineup_spots']:>11}")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        raise SystemExit("Usage: python injuries.py <players CSV> [injuries CSV out]")
    src = argv[0]
    dst = argv[1] if len(argv) > 1 else src.replace("_players.csv", "") + "_injuries.csv"
    with open(src, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    teams = summarize(rows, load_nfl_status())
    write_injuries_csv(teams, dst)
    print_table(teams)
    print(f"\nWrote {len(teams)} rows to {dst}")


if __name__ == "__main__":
    main()
