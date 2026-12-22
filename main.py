import argparse
import json
import os
import webbrowser
import csv
import random
import sys
import time
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

import requests
from requests_oauthlib import OAuth2Session

import injuries
import records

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
LEAGUE_KEY = os.getenv("YAHOO_LEAGUE_KEY", "461.l.418123")

# Web mode (--source web) reads Yahoo's league pages instead of the API.
# The league ID is the number in the league's URL: .../f1/199661
LEAGUE_ID = os.getenv("YAHOO_LEAGUE_ID", "199661")  # Bottle Drop, 2026
COOKIE_FILE = os.getenv("YAHOO_COOKIE_FILE", "yahoo_cookie.txt")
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


# ---------- HTTP: retries, backoff and pacing ----------

# Tunable from the command line (see main()).
REQUEST_DELAY = 1.0      # seconds to wait between Yahoo API calls
MAX_RETRIES = 5          # retries after the first attempt
BACKOFF_BASE = 2.0       # first retry waits ~2s, then 4s, 8s, ... (plus jitter)
BACKOFF_MAX = 60.0       # never wait longer than this between retries
RETRY_STATUSES = {429, 500, 502, 503, 504, 999}  # 999 = Yahoo's "slow down" code

_oauth_session = None
_last_request_at = 0.0


def _get_session() -> OAuth2Session:
    """Build the OAuth session once and reuse it (it refreshes its own token)."""
    global _oauth_session
    if _oauth_session is None:
        _oauth_session = get_oauth_session(token=get_token())
    return _oauth_session


def _pace():
    """Sleep so consecutive API calls are at least REQUEST_DELAY seconds apart."""
    global _last_request_at
    wait = REQUEST_DELAY - (time.monotonic() - _last_request_at)
    if wait > 0:
        time.sleep(wait)
    _last_request_at = time.monotonic()


def _backoff_seconds(attempt: int, resp=None) -> float:
    if resp is not None:
        retry_after = resp.headers.get("Retry-After")
        if retry_after and retry_after.isdigit():
            return min(float(retry_after), BACKOFF_MAX)
    delay = BACKOFF_BASE * (2 ** attempt)
    return min(delay, BACKOFF_MAX) + random.uniform(0, 1)


def yahoo_get(path: str, params=None):
    url = f"{FANTASY_ENDPOINT}{path}"
    params = dict(params or {})
    params["format"] = "json"  # force JSON

    for attempt in range(MAX_RETRIES + 1):
        _pace()
        try:
            resp = _get_session().get(url, params=params, timeout=30)
        except (requests.ConnectionError, requests.Timeout) as e:
            if attempt == MAX_RETRIES:
                raise
            wait = _backoff_seconds(attempt)
            print(f"  Network error ({e.__class__.__name__}), retrying in {wait:.1f}s "
                  f"[{attempt + 1}/{MAX_RETRIES}]")
            time.sleep(wait)
            continue

        if resp.ok:
            return resp.json()

        if resp.status_code in RETRY_STATUSES and attempt < MAX_RETRIES:
            wait = _backoff_seconds(attempt, resp)
            print(f"  HTTP {resp.status_code} from Yahoo, retrying in {wait:.1f}s "
                  f"[{attempt + 1}/{MAX_RETRIES}]")
            time.sleep(wait)
            continue

        print("Request failed:", resp.status_code)
        print("Content-Type:", resp.headers.get("Content-Type"))
        print("Body (first 2000 chars):")
        print(resp.text[:2000])
        if resp.status_code in (401, 403):
            print()
            print("Yahoo refused this login. Usually one of these:")
            print(f"  - The token in {TOKEN_FILE} is stale or came from another app or account.")
            print(f"    Delete {TOKEN_FILE} and run again to log in fresh.")
            print("  - Your Yahoo app (developer.yahoo.com/apps) doesn't have the")
            print("    'Fantasy Sports' API permission turned on. Turn it on (Read), then")
            print(f"    delete {TOKEN_FILE} and log in again.")
            print("  - YAHOO_CLIENT_ID / YAHOO_CLIENT_SECRET aren't set in this terminal,")
            print("    or belong to a different app than the token.")
        resp.raise_for_status()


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


def _team_projected(team):
    """team_projected_points.total, or None if Yahoo didn't send it."""
    for part in team[1:] if isinstance(team, list) else []:
        if isinstance(part, dict) and "team_projected_points" in part:
            try:
                return float(part["team_projected_points"]["total"])
            except (KeyError, TypeError, ValueError):
                return None
    return None


def _team_managers(team) -> str:
    """Manager nicknames from a team's metadata ("Ann & Bob" for co-managers), or ""."""
    names = [n["manager"]["nickname"] for n in _walk(team[0] if isinstance(team, list) and team else None)
             if isinstance(n, dict) and isinstance(n.get("manager"), dict) and n["manager"].get("nickname")]
    return " & ".join(dict.fromkeys(names))


def parse_scoreboard(scoreboard_json, week: int):
    """
    Parse the league scoreboard into one dict per matchup:
      {week, matchup_index, team1, team1_key, team1_points,
       team2, team2_key, team2_points, winner, status, is_playoffs,
       team1_manager, team2_manager}
    winner is "" until the matchup is final.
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
                "projected": _team_projected(team),
                "manager": _team_managers(team),
            })
        t1, t2 = parsed
        info = matchups[matchup_index]["matchup"]
        status = records.API_STATUS.get(str(info.get("status", "")), records.FINAL)
        is_playoffs = 1 if str(info.get("is_playoffs", "0")) == "1" else 0

        out.append({
            "week": week,
            "matchup_index": matchup_number,
            "team1": t1["name"],
            "team1_key": t1["key"],
            "team1_points": t1["points"],
            "team1_projected": t1["projected"],
            "team2": t2["name"],
            "team2_key": t2["key"],
            "team2_points": t2["points"],
            "team2_projected": t2["projected"],
            "winner": records.winner(t1, t2, status),
            "status": status,
            "is_playoffs": is_playoffs,
            "team1_manager": t1["manager"],
            "team2_manager": t2["manager"],
        })

    return out


def write_matchups_csv(rows, out_path: str):
    fieldnames = ["week", "matchup_index", "team1", "team1_points", "team2", "team2_points", "winner",
                  "team1_projected", "team2_projected", "status", "is_playoffs",
                  "team1_key", "team2_key", "team1_manager", "team2_manager"]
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
      player_name, player_key, roster_slot, was_starter, points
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

        # Weekly projection, when Yahoo includes it (player_projected_points).
        projected = None
        for n in _walk(player):
            if isinstance(n, dict) and isinstance(n.get("player_projected_points"), dict):
                projected = _coerce_float(n["player_projected_points"].get("total"))
                break

        if not player_key:
            continue

        was_starter = roster_slot not in ("BN", "IR", "IL", "")

        rows.append({
            "week": week,
            "team_name": team_name,
            "team_key": team_key,
            "player_name": player_name,
            "player_key": player_key,
            "nfl_team": nfl_team,
            "primary_pos": primary_pos,
            "roster_slot": roster_slot,
            "was_starter": 1 if was_starter else 0,
            "points": points,
            "projected_points": projected,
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
        "was_starter",
        "points",
        "projected_points",
        "points_vs_projected",
        "beat_projection",
        "game_status",
        "status_now",
        "was_injured",
        "injury_status",
        "missed_game",
        "absence_reason",
    ]
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(_with_projection_diff(r, fieldnames))
    missing = sum(1 for r in rows if r.get("was_starter") and r.get("projected_points") is None)
    if missing:
        print(f"Note: {missing} starters have no projected points in {out_path}")


def _with_projection_diff(r, fieldnames):
    out = {k: r.get(k) for k in fieldnames}
    pts, proj = r.get("points"), r.get("projected_points")
    known = pts is not None and proj is not None
    if "points_vs_projected" in out:
        out["points_vs_projected"] = round(pts - proj, 2) if known else None
    if "beat_projection" in out:
        out["beat_projection"] = (1 if pts > proj else 0) if known else None
    return out


def get_league_meta(league_key: str) -> dict:
    """League metadata: season, start_week, end_week, current_week, is_finished, ..."""
    data = yahoo_get(f"/league/{league_key}", params={})
    league = data["fantasy_content"]["league"]
    return league[0] if isinstance(league, list) else league


# ---------- League lookup (--list-leagues) ----------

def list_my_nfl_leagues():
    """
    Ask Yahoo for every NFL season the logged-in user has played and the
    leagues in each, so you don't have to guess the season's game number.
    Returns (games, leagues): games are {season, game_key}, leagues are
    {season, name, league_key, league_id}.
    """
    data = yahoo_get("/users;use_login=1/games;game_codes=nfl/leagues", params={})

    games, leagues = {}, {}
    for node in _walk(data):
        if "game_key" in node and "season" in node:
            games[str(node["game_key"])] = {
                "season": str(node["season"]),
                "game_key": str(node["game_key"]),
            }
        if "league_key" in node and "name" in node:
            leagues[node["league_key"]] = {
                "season": str(node.get("season", "")),
                "name": node["name"],
                "league_key": node["league_key"],
                "league_id": str(node.get("league_id", "")),
            }

    by_season = lambda r: (r["season"], r.get("name", ""))
    return sorted(games.values(), key=by_season), sorted(leagues.values(), key=by_season)


def print_my_nfl_leagues():
    games, leagues = list_my_nfl_leagues()

    print("NFL seasons on your Yahoo account (season -> game number):")
    for g in games:
        print(f"  {g['season']}  {g['game_key']}")
    print()

    if not leagues:
        print("No NFL leagues found for this Yahoo login.")
        print("Make sure you authorized with the Yahoo account that is in the league.")
        return

    print(f"{'Season':<8}{'League key':<20}{'League ID':<12}Name")
    for lg in leagues:
        print(f"{lg['season']:<8}{lg['league_key']:<20}{lg['league_id']:<12}{lg['name']}")
    print()
    print("Use the league key with --league-key, or set YAHOO_LEAGUE_KEY to it.")


def parse_weeks(spec: str):
    """Turn '1-17', '1,3,5-8' or '4' into a sorted list of unique week numbers."""
    weeks = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            lo, hi = part.split("-", 1)
            lo, hi = int(lo), int(hi)
            if lo > hi:
                raise argparse.ArgumentTypeError(f"Bad week range '{part}' (start is after end)")
            weeks.update(range(lo, hi + 1))
        else:
            weeks.add(int(part))
    if not weeks or min(weeks) < 1:
        raise argparse.ArgumentTypeError(f"Bad --weeks value '{spec}'")
    return sorted(weeks)


def season_weeks(league_key: str):
    """All weeks of the league's season that have been played (or are in progress)."""
    meta = get_league_meta(league_key)
    start = int(meta.get("start_week") or 1)
    end = int(meta.get("end_week") or 17)
    if str(meta.get("is_finished")) != "1" and meta.get("current_week"):
        end = min(end, int(meta["current_week"]))
    print(f"Season {meta.get('season', '?')} ({meta.get('name', league_key)}): weeks {start}-{end}")
    return list(range(start, end + 1)), meta.get("season")


def export_week(league_key: str, week: int, dump: bool = False):
    """Fetch one week and return (matchup_rows, player_rows)."""
    data = get_league_scoreboard(league_key, week)

    if dump:
        with open(f"raw_week_{week}.json", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        print(f"Wrote raw_week_{week}.json")

    # 1) Matchup summary + team keys for the player export
    matchups = parse_scoreboard(data, week)

    # 2) Player performance
    player_rows = []
    for m in matchups:
        for team_name, team_key, opp_name in [
            (m["team1"], m["team1_key"], m["team2"]),
            (m["team2"], m["team2_key"], m["team1"]),
        ]:
            roster_stats_json = get_team_roster_with_weekly_points(team_key, week)
            team_player_rows = parse_team_players_from_roster_stats(
                roster_stats_json, week, team_name=team_name, team_key=team_key
            )

            # attach matchup context
            for r in team_player_rows:
                r["matchup_index"] = m["matchup_index"]
                r["opponent_name"] = opp_name
                player_rows.append(r)

            print(f"  Team '{team_name}' ({team_key}): {len(team_player_rows)} players")

    sort_player_rows(player_rows)
    return matchups, player_rows


def sort_player_rows(player_rows):
    """Group by team, players in lineup order (QB, WR, RB, TE, FLEX, K, DEF,
    then bench), keeping Yahoo's order within a slot."""
    player_rows.sort(key=lambda r: (
        r["team_name"], lineup_sort_key(r["roster_slot"]), r["roster_order"]
    ))


def _weeks_label(weeks):
    if weeks == list(range(weeks[0], weeks[-1] + 1)):
        return f"{weeks[0]}-{weeks[-1]}" if len(weeks) > 1 else str(weeks[0])
    return "_".join(str(w) for w in weeks)


def main():
    global REQUEST_DELAY, MAX_RETRIES

    ap = argparse.ArgumentParser(description="Export Yahoo Fantasy Football weekly matchup + player performance")
    which = ap.add_mutually_exclusive_group()
    which.add_argument("--week", type=int, help="Single week to export (e.g. 1)")
    which.add_argument("--weeks", type=parse_weeks, help="Weeks to export, e.g. 1-17 or 1,3,5-8")
    which.add_argument("--season", action="store_true",
                       help="Export every played week of the league's season (read from Yahoo)")
    which.add_argument("--list-leagues", action="store_true",
                       help="List your NFL leagues for every season with their full league keys, then exit")
    ap.add_argument("--league-key", type=str, default=LEAGUE_KEY, help="Yahoo league key (default from env/config)")
    ap.add_argument("--matchups-out", type=str, default=None, help="Matchups CSV path")
    ap.add_argument("--players-out", type=str, default=None, help="Players CSV path")
    ap.add_argument("--injuries-out", type=str, default=None,
                    help="With --weeks/--season, injury summary CSV path")
    ap.add_argument("--nfl-season", type=int, default=None,
                    help="NFL season year for the injury reports (default: the current season)")
    ap.add_argument("--per-week", action="store_true",
                    help="With --weeks/--season, also write the usual per-week CSVs")
    ap.add_argument("--delay", type=float, default=REQUEST_DELAY,
                    help=f"Seconds to pause between Yahoo API calls (default {REQUEST_DELAY})")
    ap.add_argument("--retries", type=int, default=MAX_RETRIES,
                    help=f"Retries per API call on rate limits / server errors (default {MAX_RETRIES})")
    ap.add_argument("--dump", action="store_true", help="Dump raw league scoreboard JSON")
    ap.add_argument("--playoff-start-week", type=int, default=records.PLAYOFF_START_WEEK,
                    help="First playoff week; those games don't count toward regular-season records "
                         f"(default {records.PLAYOFF_START_WEEK or 'guess'}, or YAHOO_PLAYOFF_START_WEEK; "
                         "0 = take Yahoo's flag in API mode, guess from byes in web mode)")

    web = ap.add_argument_group("web mode (read Yahoo's league pages instead of the API)")
    web.add_argument("--source", choices=["api", "web"], default=os.getenv("YAHOO_SOURCE", "api"),
                     help="Where to read data from (default: api, or YAHOO_SOURCE)")
    web.add_argument("--league-id", type=str, default=LEAGUE_ID,
                     help=f"League ID from the league URL (default {LEAGUE_ID}, or YAHOO_LEAGUE_ID)")
    web.add_argument("--cookie-file", type=str, default=COOKIE_FILE,
                     help=f"File holding your browser's Yahoo Cookie header (default {COOKIE_FILE})")
    web.add_argument("--year", type=int, default=None,
                     help="Season to read, e.g. 2025 (default: the current one). A past season needs "
                          "that season's --league-id; it also sets --nfl-season")
    web.add_argument("--game-key", type=str, default=None,
                     help="Season game number for team/player keys (read from the page if not given)")
    web.add_argument("--save-html", nargs="?", const="web_pages", default=None, metavar="DIR",
                     help="Save every page fetched into DIR (default web_pages) for debugging")
    args = ap.parse_args()

    REQUEST_DELAY = max(0.0, args.delay)
    MAX_RETRIES = max(0, args.retries)

    if args.list_leagues:
        if args.source == "web":
            ap.error("--list-leagues needs the API; drop --source web")
        print_my_nfl_leagues()
        return

    if args.week is None and args.weeks is None and not args.season:
        ap.error("one of --week, --weeks, --season or --list-leagues is required")
    if args.year and not args.nfl_season:
        args.nfl_season = args.year

    if args.source == "web":
        from yahoo_web import WebLoginError, WebParseError, WebSource, YahooWeb
        try:
            source = WebSource(
                YahooWeb(args.league_id, args.cookie_file,
                         save_html_dir=args.save_html or ("web_pages" if args.dump else None),
                         delay=max(1.0, REQUEST_DELAY), retries=MAX_RETRIES, year=args.year),
                game_key=args.game_key,
            )
        except WebLoginError as e:
            raise SystemExit(f"Error: {e}")

        def fetch_week(week):
            matchups, players = source.export_week(week)
            sort_player_rows(players)
            return matchups, players

        def get_season():
            weeks = source.season_weeks()
            season = args.league_id
            return weeks, season

        fatal_errors = (ScoreboardParseError, WebLoginError, WebParseError)
        stop_errors = (WebLoginError,)
    else:
        def fetch_week(week):
            return export_week(args.league_key, week, dump=args.dump)

        def get_season():
            return season_weeks(args.league_key)

        fatal_errors = (ScoreboardParseError,)
        stop_errors = ()

    # ----- Single week: same files and behaviour as before -----
    if args.week is not None:
        matchups_out = args.matchups_out or f"yahoo_week_{args.week}.csv"
        players_out = args.players_out or f"yahoo_week_{args.week}_players.csv"

        try:
            matchup_rows, player_rows = fetch_week(args.week)
        except fatal_errors as e:
            raise SystemExit(f"Error: {e}")

        injuries.mark_missed_games(player_rows, injuries.load_nfl_status(args.nfl_season))
        if args.playoff_start_week:
            records.mark_playoffs(matchup_rows, args.playoff_start_week)
        write_matchups_csv(matchup_rows, matchups_out)
        print(f"Wrote {len(matchup_rows)} rows to {matchups_out}")
        write_players_csv(player_rows, players_out)
        print(f"Wrote {len(player_rows)} rows to {players_out}")
        print("Export time:", datetime.now(timezone.utc).isoformat())
        return

    # ----- Multiple weeks: one combined CSV for matchups and one for players -----
    if args.season:
        try:
            weeks, season = get_season()
        except fatal_errors as e:
            raise SystemExit(f"Error: {e}")
        label = f"season_{season}" if season else f"season_{args.league_key.replace('.', '_')}"
    else:
        weeks = args.weeks
        label = f"weeks_{_weeks_label(weeks)}"

    matchups_out = args.matchups_out or f"yahoo_{label}.csv"
    players_out = args.players_out or f"yahoo_{label}_players.csv"

    all_matchups, all_players, failed = [], [], []
    for i, week in enumerate(weeks, 1):
        print(f"Week {week} ({i}/{len(weeks)})")
        try:
            matchup_rows, player_rows = fetch_week(week)
        except stop_errors as e:
            # An expired cookie fails every week the same way, so stop now.
            raise SystemExit(f"Error: {e}")
        except Exception as e:
            # Keep going so one bad week doesn't throw away the rest of the season.
            print(f"  !! Week {week} failed: {e}")
            failed.append(week)
            continue

        all_matchups.extend(matchup_rows)
        all_players.extend(player_rows)

        if args.per_week:
            write_matchups_csv(records.mark_playoffs(matchup_rows, args.playoff_start_week)
                               if args.playoff_start_week else matchup_rows, f"yahoo_week_{week}.csv")
            write_players_csv(player_rows, f"yahoo_week_{week}_players.csv")

    if all_matchups and not all_players:
        print("WARNING: the matchup pages had no players in them. Yahoo's page may look different "
              "(for example an older season); rerun one week with --save-html and send the files.")
    records.mark_playoffs(all_matchups, args.playoff_start_week)
    write_matchups_csv(all_matchups, matchups_out)
    print(f"Wrote {len(all_matchups)} rows to {matchups_out}")
    unfinished = sorted({m["week"] for m in all_matchups if m.get("status") != records.FINAL})
    if unfinished:
        print(f"Not final yet (left out of records until they are): week {', '.join(map(str, unfinished))}")
    # Also fills missed_game / absence_reason on each player row.
    injury_teams = injuries.summarize(all_players, injuries.load_nfl_status(args.nfl_season))
    write_players_csv(all_players, players_out)
    print(f"Wrote {len(all_players)} rows to {players_out}")
    injuries_out = args.injuries_out or f"yahoo_{label}_injuries.csv"
    injuries.write_injuries_csv(injury_teams, injuries_out)
    injuries.print_table(injury_teams)
    print(f"Wrote {len(injury_teams)} rows to {injuries_out}")
    print("Export time:", datetime.now(timezone.utc).isoformat())

    if failed:
        print(f"WARNING: these weeks failed and are missing from the CSVs: {failed}")
        extra = " --source web" if args.source == "web" else ""
        print(f"Re-run just those with: python main.py --weeks {','.join(map(str, failed))}{extra}")
        sys.exit(1)


if __name__ == "__main__":
    main()
