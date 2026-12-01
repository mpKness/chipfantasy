import argparse
import json
import os
import webbrowser
import csv
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

import requests
from requests_oauthlib import OAuth2Session

# ========= CONFIG (PLEASE MOVE SECRETS TO ENV VARS) =========
# RECOMMENDED:
# export YAHOO_CLIENT_ID="..."
# export YAHOO_CLIENT_SECRET="..."
# export YAHOO_LEAGUE_KEY="461.l.418123"

CLIENT_ID = os.getenv("YAHOO_CLIENT_ID", "YOUR_CLIENT_ID")
CLIENT_SECRET = os.getenv("YAHOO_CLIENT_SECRET", "YOUR_CLIENT_SECRET")
REDIRECT_URI = os.getenv("YAHOO_REDIRECT_URI", "https://localhost/callback")
TOKEN_FILE = os.getenv("YAHOO_TOKEN_FILE", "yahoo_token.json")

# Use the numeric league key from your JSON
# 461.l.418123 is fantasy football 2025
# 449.l.979792 is fantasy football 2024
LEAGUE_KEY = os.getenv("YAHOO_LEAGUE_KEY", "449.l.418123")
# ===========================================================

AUTH_BASE_URL = "https://api.login.yahoo.com/oauth2/request_auth"
TOKEN_URL = "https://api.login.yahoo.com/oauth2/get_token"
FANTASY_ENDPOINT = "https://fantasysports.yahooapis.com/fantasy/v2"


def save_token(token: dict):
    with open(TOKEN_FILE, "w") as f:
        json.dump(token, f, indent=2)


def load_token():
    if not os.path.exists(TOKEN_FILE):
        return None
    with open(TOKEN_FILE, "r") as f:
        return json.load(f)


def get_oauth_session(token=None, auto_refresh=True) -> OAuth2Session:
    extra = {"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}

    if token and auto_refresh:
        return OAuth2Session(
            CLIENT_ID,
            token=token,
            auto_refresh_url=TOKEN_URL,
            auto_refresh_kwargs=extra,
            token_updater=save_token,
            redirect_uri=REDIRECT_URI,
        )
    return OAuth2Session(CLIENT_ID, redirect_uri=REDIRECT_URI)


def do_initial_auth_flow():
    oauth = get_oauth_session()
    auth_url, _ = oauth.authorization_url(AUTH_BASE_URL)

    print("Open this URL in your browser and authorize the app:")
    print(auth_url)
    print()

    try:
        webbrowser.open(auth_url)
    except Exception:
        pass

    redirect_response = input(
        "After approving, paste the FULL redirect URL from your browser here:\n> "
    ).strip()

    parsed = urlparse(redirect_response)
    code = parse_qs(parsed.query).get("code")
    if not code:
        raise RuntimeError("Could not find 'code' parameter in the URL you pasted.")
    code = code[0]

    token = oauth.fetch_token(
        TOKEN_URL,
        code=code,
        client_secret=CLIENT_SECRET,
        include_client_id=True,
    )
    save_token(token)
    print("Token saved to", TOKEN_FILE)
    return token


def get_token():
    token = load_token()
    if token:
        return token
    return do_initial_auth_flow()


def yahoo_get(path: str, params=None):
    token = get_token()
    oauth = get_oauth_session(token=token)

    url = f"{FANTASY_ENDPOINT}{path}"
    params = params or {}
    params["format"] = "json"  # force JSON

    resp = oauth.get(url, params=params)

    if not resp.ok:
        print("Request failed:", resp.status_code)
        print("Content-Type:", resp.headers.get("Content-Type"))
        print("Body (first 500 chars):")
        print(resp.text[:500])
        resp.raise_for_status()

    return resp.json()


def get_league_scoreboard(league_key: str, week: int):
    path = f"/league/{league_key}/scoreboard"
    return yahoo_get(path, params={"week": str(week)})


# ---------- Scoreboard parsing ----------

class ScoreboardParseError(RuntimeError):
    """Raised when Yahoo's scoreboard JSON is missing something we rely on."""


def _team_field(team, field: str, matchup_number: int):
    """Pull a field like "name" or "team_key" out of a team's metadata list."""
    meta = team[0] if isinstance(team, list) and team else None
    if isinstance(meta, list):
        for item in meta:
            if isinstance(item, dict) and field in item:
                return item[field]
    raise ScoreboardParseError(
        f"Matchup {matchup_number}: a team has no '{field}' in its metadata. "
        "Rerun with --dump and check raw_week_<N>.json."
    )


def _team_points(team, team_name: str, matchup_number: int) -> float:
    for part in team[1:] if isinstance(team, list) else []:
        if isinstance(part, dict) and "team_points" in part:
            try:
                return float(part["team_points"]["total"])
            except (KeyError, TypeError, ValueError):
                break
    raise ScoreboardParseError(
        f"Matchup {matchup_number}: could not read team_points.total for '{team_name}'."
    )


def parse_scoreboard(scoreboard_json, week: int):
    """
    Parse the league scoreboard into one dict per matchup:
      {week, matchup_index, team1, team1_key, team1_points,
       team2, team2_key, team2_points, winner}
    """
    try:
        league_list = scoreboard_json["fantasy_content"]["league"]
        matchups = league_list[1]["scoreboard"]["0"]["matchups"]
    except (KeyError, IndexError, TypeError) as e:
        raise ScoreboardParseError(
            f"Week {week}: scoreboard response doesn't have the expected "
            f"fantasy_content.league[1].scoreboard.0.matchups path (missing {e}). "
            "Check the league key and week, or rerun with --dump."
        ) from e

    out = []
    for matchup_index in sorted((k for k in matchups if str(k).isdigit()), key=int):
        matchup_number = int(matchup_index) + 1
        try:
            teams_container = matchups[matchup_index]["matchup"]["0"]["teams"]
        except (KeyError, TypeError) as e:
            raise ScoreboardParseError(
                f"Week {week}, matchup {matchup_number}: no teams found (missing {e})."
            ) from e

        teams = [entry["team"] for k, entry in teams_container.items() if str(k).isdigit()]
        if len(teams) != 2:
            print(f"Warning: week {week}, matchup {matchup_number} has {len(teams)} teams; skipping.")
            continue

        parsed = []
        for team in teams:
            name = _team_field(team, "name", matchup_number)
            parsed.append({
                "name": name,
                "key": _team_field(team, "team_key", matchup_number),
                "points": _team_points(team, name, matchup_number),
            })
        t1, t2 = parsed

        if t1["points"] > t2["points"]:
            winner = t1["name"]
        elif t2["points"] > t1["points"]:
            winner = t2["name"]
        else:
            winner = "TIE"

        out.append({
            "week": week,
            "matchup_index": matchup_number,
            "team1": t1["name"],
            "team1_key": t1["key"],
            "team1_points": t1["points"],
            "team2": t2["name"],
            "team2_key": t2["key"],
            "team2_points": t2["points"],
            "winner": winner,
        })

    return out


def write_matchups_csv(rows, out_path: str):
    fieldnames = ["week", "matchup_index", "team1", "team1_points", "team2", "team2_points", "winner"]
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


# ---------- Player export (roster + weekly player_points) ----------

# Yahoo's lineup order. Slots not listed here (e.g. leagues with custom
# positions) sort after starters but before the bench.
LINEUP_SLOT_ORDER = ["QB", "WR", "RB", "TE", "W/R/T", "W/R", "W/T", "Q/W/R/T", "K", "DEF", "D"]
_BENCH_SLOT_ORDER = ["BN", "IR", "IL", ""]


def lineup_sort_key(slot: str):
    if slot in LINEUP_SLOT_ORDER:
        return LINEUP_SLOT_ORDER.index(slot)
    if slot in _BENCH_SLOT_ORDER:
        return 100 + _BENCH_SLOT_ORDER.index(slot)
    return 50

def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item)


def _iter_numeric_dict(d):
    if not isinstance(d, dict):
        return
    for k in sorted([k for k in d.keys() if str(k).isdigit()], key=lambda s: int(s)):
        yield d[k]


def _coerce_float(x):
    try:
        return float(x)
    except Exception:
        return None


def get_team_roster_with_weekly_points(team_key: str, week: int):
    """
    This is the critical endpoint:
      roster for that week + players + weekly stats/points
    """
    path = f"/team/{team_key}/roster;week={week}/players/stats;type=week;week={week}"
    return yahoo_get(path, params={})


def _pick_best_players_container(json_obj):
    """
    Find the largest 'players' container (by count) anywhere in the response.
    Yahoo nesting varies, so we choose the one with the biggest count.
    """
    candidates = []
    for n in _walk(json_obj):
        if isinstance(n, dict) and "players" in n and isinstance(n["players"], dict):
            candidates.append(n["players"])
    if not candidates:
        return None

    def score(players_dict):
        c = players_dict.get("count")
        try:
            return int(c)
        except Exception:
            return 0

    return max(candidates, key=score)


def parse_team_players_from_roster_stats(roster_stats_json, week: int, team_name: str, team_key: str):
    """
    Returns rows:
      player_name, player_key, roster_slot, is_starter, points
    Handles the Yahoo shape you saw:
      player: [ [meta dicts...], {selected_position:[...]} ]  (roster-only)
    AND the roster+stats shape:
      player: [ [meta dicts...], {player_points:{total:...}, ...}, {selected_position:[...]} ] (sometimes)
    We'll search within each player node for selected_position and player_points.
    """
    players_container = _pick_best_players_container(roster_stats_json)
    if not players_container:
        return []

    rows = []
    for roster_order, entry in enumerate(_iter_numeric_dict(players_container)):
        if not isinstance(entry, dict):
            continue
        player = entry.get("player")
        if not isinstance(player, list) or len(player) == 0:
            continue

        # meta is often player[0] as list of dicts
        meta_list = player[0] if isinstance(player[0], list) else []

        player_key = ""
        player_name = ""
        primary_pos = ""
        nfl_team = ""

        for d in meta_list:
            if not isinstance(d, dict):
                continue
            if "player_key" in d:
                player_key = d["player_key"]
            if "name" in d and isinstance(d["name"], dict):
                player_name = d["name"].get("full", player_name)
            if "primary_position" in d:
                primary_pos = d.get("primary_position") or primary_pos
            if "editorial_team_abbr" in d:
                nfl_team = d.get("editorial_team_abbr") or nfl_team

        # Find roster slot anywhere in player structure
        roster_slot = ""
        for n in _walk(player):
            if isinstance(n, dict) and "selected_position" in n:
                sp = n["selected_position"]
                if isinstance(sp, list):
                    for x in sp:
                        if isinstance(x, dict) and "position" in x:
                            roster_slot = x["position"]
                            break
            if roster_slot:
                break

        # Find weekly points anywhere in player structure
        points = None
        for n in _walk(player):
            if isinstance(n, dict) and "player_points" in n and isinstance(n["player_points"], dict):
                points = _coerce_float(n["player_points"].get("total"))
                break

        if not player_key:
            continue

        is_starter = roster_slot not in ("BN", "IR", "IL", "")

        rows.append({
            "week": week,
            "team_name": team_name,
            "team_key": team_key,
            "player_name": player_name,
            "player_key": player_key,
            "nfl_team": nfl_team,
            "primary_pos": primary_pos,
            "roster_slot": roster_slot,
            "is_starter": 1 if is_starter else 0,
            "points": points,
            "roster_order": roster_order,
        })

    return rows

def write_players_csv(rows, out_path: str):
    fieldnames = [
        "week",
        "matchup_index",
        "team_name",
        "team_key",
        "opponent_name",
        "player_name",
        "player_key",
        "nfl_team",
        "primary_pos",
        "roster_slot",
        "is_starter",
        "points",
    ]
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in fieldnames})


def main():
    ap = argparse.ArgumentParser(description="Export Yahoo Fantasy Football weekly matchup + player performance")
    ap.add_argument("--week", type=int, required=True, help="Week number to export (e.g. 1)")
    ap.add_argument("--league-key", type=str, default=LEAGUE_KEY, help="Yahoo league key (default from env/config)")
    ap.add_argument("--matchups-out", type=str, default=None, help="Matchups CSV path")
    ap.add_argument("--players-out", type=str, default=None, help="Players CSV path")
    ap.add_argument("--dump", action="store_true", help="Dump raw league scoreboard JSON")
    args = ap.parse_args()

    matchups_out = args.matchups_out or f"yahoo_week_{args.week}.csv"
    players_out = args.players_out or f"yahoo_week_{args.week}_players.csv"

    data = get_league_scoreboard(args.league_key, args.week)

    if args.dump:
        with open(f"raw_week_{args.week}.json", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        print(f"Wrote raw_week_{args.week}.json")

    try:
        matchups = parse_scoreboard(data, args.week)
    except ScoreboardParseError as e:
        raise SystemExit(f"Error: {e}")

    # 1) Matchup summary CSV
    write_matchups_csv(matchups, matchups_out)
    print(f"Wrote {len(matchups)} rows to {matchups_out}")

    # 2) Player performance CSV
    all_player_rows = []
    for m in matchups:
        for team_name, team_key, opp_name in [
            (m["team1"], m["team1_key"], m["team2"]),
            (m["team2"], m["team2_key"], m["team1"]),
        ]:
            roster_stats_json = get_team_roster_with_weekly_points(team_key, args.week)
            team_player_rows = parse_team_players_from_roster_stats(
                roster_stats_json, args.week, team_name=team_name, team_key=team_key
            )

            # attach matchup context
            for r in team_player_rows:
                r["matchup_index"] = m["matchup_index"]
                r["opponent_name"] = opp_name
                all_player_rows.append(r)

            print(f"  Team '{team_name}' ({team_key}): {len(team_player_rows)} players")

    # Sort: group by team, players in lineup order (QB, WR, RB, TE, FLEX, K, DEF,
    # then bench), keeping Yahoo's order within a slot.
    all_player_rows.sort(key=lambda r: (
        r["team_name"], lineup_sort_key(r["roster_slot"]), r["roster_order"]
    ))

    write_players_csv(all_player_rows, players_out)
    print(f"Wrote {len(all_player_rows)} rows to {players_out}")

    print("Export time:", datetime.now(timezone.utc).isoformat())


if __name__ == "__main__":
    main()
