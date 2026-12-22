"""
Web fallback for main.py: reads Yahoo's own league pages (as you, logged in)
instead of the Fantasy API, and returns rows in the same shape main.py writes.

Login: paste the Cookie header from your browser into yahoo_cookie.txt.
See README.md, "Web mode", for the exact steps.
"""

import os
import random
import re
import time
from datetime import date

import requests

import records

try:
    from bs4 import BeautifulSoup
except ImportError:  # pragma: no cover - friendly message instead of a traceback
    BeautifulSoup = None

BASE = "https://football.fantasysports.yahoo.com/f1"
SITE = "https://football.fantasysports.yahoo.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

REQUEST_DELAY = 1.5
MAX_RETRIES = 3


class WebLoginError(RuntimeError):
    """Yahoo sent us to the sign-in page: the cookie is missing or expired."""


class WebParseError(RuntimeError):
    """A page didn't look the way the parser expects."""


# ---------- Session ----------

def load_cookie(path: str) -> str:
    if not os.path.exists(path):
        raise WebLoginError(
            f"No cookie file at {path}. Copy the Cookie header from your browser "
            "into that file (see README, 'Web mode')."
        )
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read().strip()
    # Accept either the bare value or a pasted "cookie: ..." / "Cookie: ..." line.
    raw = re.sub(r"^\s*cookie\s*:\s*", "", raw, flags=re.I)
    raw = " ".join(raw.split())
    if "=" not in raw:
        raise WebLoginError(f"{path} doesn't look like a Cookie header (no name=value pairs).")
    return raw


def default_year(today: date = None) -> int:
    """The fantasy season in progress: from August on it's this year's, before that last year's."""
    today = today or date.today()
    return today.year if today.month >= 8 else today.year - 1


def base_url(year: int = None, today: date = None) -> str:
    """League pages live at /f1/<league> for the current season and at /<year>/f1/<league>
    for past seasons (each season of a keeper league has its own league ID)."""
    if year and int(year) < default_year(today):
        return f"{SITE}/{int(year)}/f1"
    return BASE


class YahooWeb:
    def __init__(self, league_id: str, cookie_file: str, save_html_dir: str = None,
                 delay: float = REQUEST_DELAY, retries: int = MAX_RETRIES, year: int = None):
        if BeautifulSoup is None:
            raise SystemExit("Web mode needs BeautifulSoup: pip install -r requirements.txt")
        self.league_id = str(league_id)
        self.base = base_url(year)
        self.save_html_dir = save_html_dir
        self.delay = delay
        self.retries = retries
        self._last = 0.0
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Cookie": load_cookie(cookie_file),
        })

    def _pace(self):
        wait = self.delay - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait + random.uniform(0, 0.5))
        self._last = time.monotonic()

    def get_html(self, path: str, params=None, save_as: str = None) -> str:
        url = f"{self.base}/{self.league_id}{path}"
        for attempt in range(self.retries + 1):
            self._pace()
            try:
                resp = self.s.get(url, params=params, timeout=30, allow_redirects=True)
            except (requests.ConnectionError, requests.Timeout) as e:
                if attempt == self.retries:
                    raise
                print(f"  Network error ({e.__class__.__name__}), retrying...")
                time.sleep(2 * (2 ** attempt))
                continue

            if "login.yahoo.com" in resp.url or "Sign in to Yahoo" in resp.text[:20000]:
                raise WebLoginError(
                    "Yahoo sent the request to its sign-in page, so the cookie is missing or "
                    "expired. Copy a fresh Cookie header into your cookie file and try again."
                )
            if resp.status_code in (429, 500, 502, 503, 504, 999) and attempt < self.retries:
                wait = 5 * (2 ** attempt)
                print(f"  HTTP {resp.status_code} from Yahoo, retrying in {wait}s")
                time.sleep(wait)
                continue
            resp.raise_for_status()

            if self.save_html_dir and save_as:
                os.makedirs(self.save_html_dir, exist_ok=True)
                with open(os.path.join(self.save_html_dir, save_as), "w", encoding="utf-8") as f:
                    f.write(resp.text)
            return resp.text
        raise RuntimeError(f"Gave up on {url}")


# ---------- Parsing ----------
#
# Layout checked against the real Bottle Drop pages on 2026-12-01:
#   scoreboard  /f1/<league>?matchup_week=<w>&module=matchups
#               -> links like /f1/<league>/matchup?week=1&mid1=8&mid2=1
#   matchup     /f1/<league>/matchup?week=<w>&mid1=<a>&mid2=<b>
#               -> #matchup-header (team names, team links, totals)
#               -> #statTable1 (starters) and #statTable2 (bench, inside a
#                  hidden #bench-table div but present in the HTML)
# Each roster row is mirrored around the position column:
#   stats | player | proj | pts | (hidden pos) | POS | (hidden pos) | pts | proj | player | stats

MATCHUP_LINK_RE = re.compile(r"/matchup\?week=(\d+)&(?:amp;)?mid1=(\d+)&(?:amp;)?mid2=(\d+)")
WEEK_LINK_RE = re.compile(r"matchup_week=(\d+)")


def _soup(html: str):
    return BeautifulSoup(html, "html.parser")


def _text(el) -> str:
    return " ".join(el.get_text(" ", strip=True).split()) if el is not None else ""


def _num(s):
    s = (s or "").strip().replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def find_game_key(html: str, league_id: str):
    """Yahoo's season game number (e.g. 470 for 2026) appears as '470.l.<league>' in the page."""
    m = re.search(r"(\d{3,4})\.l\.%s\b" % re.escape(str(league_id)), html)
    return m.group(1) if m else None


def parse_scoreboard_links(html: str, week: int = None):
    """Return [(week, team_id_1, team_id_2), ...] in the order Yahoo lists the matchups."""
    seen, out = set(), []
    for m in MATCHUP_LINK_RE.finditer(html):
        w, a, b = int(m.group(1)), m.group(2), m.group(3)
        if week is not None and w != week:
            continue
        key = (w, frozenset((a, b)))
        if key in seen:
            continue
        seen.add(key)
        out.append((w, a, b))
    return out


def parse_season_weeks(html: str):
    """Week numbers in the league page's week picker, e.g. [1..17]."""
    weeks = sorted({int(w) for w in WEEK_LINK_RE.findall(html)})
    return weeks


# Yahoo's short team names, keyed by the team part of a sports.yahoo.com game address
# ("green-bay-packers-chicago-bears-20251220003"). Older seasons' matchup pages don't
# print "GB - QB" under the player, so the team comes from that address instead.
NFL_TEAMS = {
    "arizona-cardinals": "Ari", "atlanta-falcons": "Atl", "baltimore-ravens": "Bal",
    "buffalo-bills": "Buf", "carolina-panthers": "Car", "chicago-bears": "Chi",
    "cincinnati-bengals": "Cin", "cleveland-browns": "Cle", "dallas-cowboys": "Dal",
    "denver-broncos": "Den", "detroit-lions": "Det", "green-bay-packers": "GB",
    "houston-texans": "Hou", "indianapolis-colts": "Ind", "jacksonville-jaguars": "Jax",
    "kansas-city-chiefs": "KC", "las-vegas-raiders": "LV", "los-angeles-chargers": "LAC",
    "los-angeles-rams": "LAR", "miami-dolphins": "Mia", "minnesota-vikings": "Min",
    "new-england-patriots": "NE", "new-orleans-saints": "NO", "new-york-giants": "NYG",
    "new-york-jets": "NYJ", "philadelphia-eagles": "Phi", "pittsburgh-steelers": "Pit",
    "san-francisco-49ers": "SF", "seattle-seahawks": "Sea", "tampa-bay-buccaneers": "TB",
    "tennessee-titans": "Ten", "washington-commanders": "Was",
    # Older names, for seasons before the renames.
    "oakland-raiders": "LV", "san-diego-chargers": "LAC", "st-louis-rams": "LAR",
    "washington-redskins": "Was", "washington-football-team": "Was",
}
GAME_URL_RE = re.compile(r"/nfl/([a-z0-9-]+?)-\d{8,}/?")
PLAYER_URL_RE = re.compile(r"/nfl/players/(\d+)")
PPS_RE = re.compile(r"#pps-(\d+)")
POSITIONS = {"QB", "RB", "WR", "TE", "K", "DEF"}


def team_from_game(td):
    """The player's NFL team from his game link: "@ Chi" means he's the away team (listed
    first in the address), "vs" the home team. Blank for a bye or an unknown address."""
    link = td.select_one(".ysf-game-status a[href*='/nfl/']")
    m = GAME_URL_RE.search(link.get("href", "")) if link is not None else None
    if not m:
        return ""
    slug = m.group(1)
    away = next((k for k in NFL_TEAMS if slug.startswith(k + "-")), None)
    home = next((k for k in NFL_TEAMS if slug.endswith("-" + k)), None)
    if not away or not home:
        return ""
    return NFL_TEAMS[away] if "@" in _text(link) else NFL_TEAMS[home]


def _parse_player_cell(td, pts_td=None, slot=""):
    if td is None:
        return None
    a = td.select_one("a.name[data-ys-playerid]") or td.select_one("a.name")
    if a is None:
        return None
    # The id sits on the name link on this season's pages. Older seasons' pages leave it off
    # the name: there it's on the video link, the points link (#pps-<id>) or the address.
    player_id = a.get("data-ys-playerid")
    if not player_id:
        note = td.select_one("[data-ys-playerid]")
        pps = pts_td.select_one("a[href^='#pps-']") if pts_td is not None else None
        m = PLAYER_URL_RE.search(a.get("href", ""))
        if note is not None:
            player_id = note["data-ys-playerid"]
        elif pps is not None:
            player_id = PPS_RE.search(pps["href"]).group(1)
        elif m:
            player_id = m.group(1)
        else:
            return None
    name = a.get("title") or _text(a)
    team_pos = ""
    holder = a.find_parent(class_="ysf-player-name") or td
    span = holder.select_one("span.D-b span.Fz-xxs") or holder.select_one("span.Fz-xxs")
    if span is not None:
        team_pos = _text(span)
    # "Bal - QB" on this season's pages; just "- DEF" (no team) on older seasons' pages.
    nfl_team, dash, pos = team_pos.partition("-")
    nfl_team, pos = (nfl_team.strip(), pos.strip()) if dash else (team_pos.strip(), "")
    if not nfl_team:
        nfl_team = team_from_game(td)
    if not pos and "/nfl/teams/" in a.get("href", ""):
        pos = "DEF"
    if not pos and slot.upper() in POSITIONS:
        pos = slot.upper()  # bench and flex players get theirs from NFL rosters later
    # Injury tag (IR, O, Q, D, NA...). Yahoo shows the player's status as of
    # today on every week's page, not the status he had that week.
    status_el = td.select_one(".ysf-player-status")
    # "Bye", "Final W 24-19 @ Mia", or kickoff time; blank on older layouts.
    game_el = td.select_one(".ysf-game-status")
    return {
        "player_id": player_id,
        "player_name": name,
        "nfl_team": nfl_team,
        "primary_pos": pos,
        "status_now": _text(status_el),
        "game_status": _text(game_el),
    }


def _manager_name(link, team_re) -> str:
    """The manager's Yahoo nickname under a team's name in the matchup header ("" if it isn't
    there). Co-managers come out as "Ann & Bob"."""
    for box in link.parents:
        if len({m.group(1) for a in box.select("a[href]") if (m := team_re.search(a["href"]))}) > 1:
            return ""  # this box holds both teams, so the name could be either's
        names = [n for n in (_text(el) for el in box.select(".user-id")) if n]
        if names:
            return " & ".join(dict.fromkeys(names))
    return ""


def _parse_header(soup, league_id: str):
    header = soup.select_one("#matchup-header")
    if header is None:
        raise WebParseError("No #matchup-header on the matchup page.")
    team_re = re.compile(r"/f1/%s/(\d+)/?$" % re.escape(str(league_id)))
    teams = []
    for a in header.select("a.F-link[href]"):
        m = team_re.search(a["href"])
        name = _text(a)
        if m and name and m.group(1) not in [t["id"] for t in teams]:
            teams.append({"id": m.group(1), "name": name, "manager": _manager_name(a, team_re)})
    if len(teams) != 2:
        raise WebParseError(f"Expected 2 teams in the matchup header, found {len(teams)}.")
    scores = [_num(_text(td)) for td in header.select("td.Fz-xxl")]
    if len(scores) >= 2:
        teams[0]["points"], teams[1]["points"] = scores[0], scores[1]
    # The row under the score reads "<proj> | Orig Proj | <proj>".
    for th in header.find_all("th"):
        if "proj" in _text(th).lower():
            tds = th.parent.find_all("td", recursive=False)
            if len(tds) >= 2:
                teams[0]["projected"] = _num(_text(tds[0]))
                teams[1]["projected"] = _num(_text(tds[-1]))
            break
    return teams


def _slot_index(tds):
    for i, td in enumerate(tds):
        classes = td.get("class") or []
        if "Bdrstart" in classes and "Hidden" not in classes:
            return i
    return 5 if len(tds) >= 11 else None


def _parse_roster_tables(soup):
    """Return ([(side, roster_order, slot, player_dict, points, projected), ...],
    [total1, total2], [projected_total1, projected_total2]) for the starters table."""
    rows = []
    order = [0, 0]
    totals = [None, None]
    proj_totals = [None, None]
    for table_id in ("statTable1", "statTable2"):
        table = soup.find("table", id=table_id)
        if table is None:
            continue
        body = table.find("tbody") or table
        for tr in body.find_all("tr", recursive=False):
            tds = tr.find_all("td", recursive=False)
            i = _slot_index(tds)
            if i is None or i < 4 or i + 4 >= len(tds):
                continue
            slot = _text(tds[i])
            if slot.upper() == "TOTAL":
                if table_id == "statTable1":
                    totals = [_num(_text(tds[i - 2])), _num(_text(tds[i + 2]))]
                    proj_totals = [_num(_text(tds[i - 3])), _num(_text(tds[i + 3]))]
                continue
            for side, p_td, proj_td, pts_td in ((0, tds[i - 4], tds[i - 3], tds[i - 2]),
                                                (1, tds[i + 4], tds[i + 3], tds[i + 2])):
                player = _parse_player_cell(p_td, pts_td, slot)
                if player is None:  # empty slot on this side
                    continue
                rows.append((side, order[side], slot, player,
                             _num(_text(pts_td)), _num(_text(proj_td))))
                order[side] += 1
    return rows, totals, proj_totals


def parse_matchup_page(html: str, league_id: str, week: int, game_key: str,
                       matchup_index: int):
    """
    Returns (matchup_row, player_rows) in the same shape main.py's API path builds.
    """
    soup = _soup(html)
    teams = _parse_header(soup, league_id)
    for t in teams:
        t["key"] = f"{game_key}.l.{league_id}.t.{t['id']}" if game_key else f"t.{t['id']}"

    roster, totals, proj_totals = _parse_roster_tables(soup)
    player_rows = []
    for side, roster_order, slot, p, points, projected in roster:
        team, opp = teams[side], teams[1 - side]
        player_rows.append({
            "week": week,
            "matchup_index": matchup_index,
            "team_name": team["name"],
            "team_key": team["key"],
            "opponent_name": opp["name"],
            "player_name": p["player_name"],
            "player_key": f"{game_key}.p.{p['player_id']}" if game_key else p["player_id"],
            "nfl_team": p["nfl_team"],
            "primary_pos": p["primary_pos"],
            "roster_slot": slot,
            "was_starter": 0 if slot in ("BN", "IR", "IL", "") else 1,
            "points": points,
            "projected_points": projected,
            "game_status": p["game_status"],
            "status_now": p["status_now"],
            "roster_order": roster_order,
        })

    # Prefer the header score; fall back to the starters table TOTAL row.
    for t, total, proj_total in zip(teams, totals, proj_totals):
        if t.get("projected") is None:
            t["projected"] = proj_total
        if t.get("points") is None:
            t["points"] = total
        if t["points"] is None:
            raise WebParseError(f"Week {week}: no score found for '{t['name']}'.")

    t1, t2 = teams
    status = records.matchup_status(player_rows)

    matchup = {
        "week": week,
        "matchup_index": matchup_index,
        "team1": t1["name"],
        "team1_key": t1["key"],
        "team1_points": t1["points"],
        "team1_projected": t1.get("projected"),
        "team2": t2["name"],
        "team2_key": t2["key"],
        "team2_points": t2["points"],
        "team2_projected": t2.get("projected"),
        "winner": records.winner(t1, t2, status),
        "status": status,
        "team1_manager": t1["manager"],
        "team2_manager": t2["manager"],
    }
    return matchup, player_rows


# ---------- High-level: what main.py calls ----------

class WebSource:
    def __init__(self, yw: YahooWeb, game_key: str = None):
        self.yw = yw
        self.game_key = game_key
        self.current_week = None  # set by season_weeks(); earlier weeks are final

    def _note_game_key(self, html):
        if not self.game_key:
            self.game_key = find_game_key(html, self.yw.league_id)

    def season_weeks(self):
        """Weeks 1..current (or the last week once the season is over)."""
        html = self.yw.get_html("", save_as="league_home.html")
        self._note_game_key(html)
        all_weeks = parse_season_weeks(html) or list(range(1, 18))
        current = [w for w, _, _ in parse_scoreboard_links(html)]
        end = current[0] if current else all_weeks[-1]
        self.current_week = end
        weeks = [w for w in all_weeks if w <= end]
        print(f"Web: league {self.yw.league_id}, weeks {weeks[0]}-{weeks[-1]} "
              f"(game key {self.game_key or '?'})")
        return weeks

    def export_week(self, week: int, dump: bool = False):
        html = self.yw.get_html("", params={"matchup_week": week, "module": "matchups"},
                                save_as=f"scoreboard_week_{week}.html")
        self._note_game_key(html)
        links = parse_scoreboard_links(html, week)
        if not links:
            raise WebParseError(
                f"Week {week}: no matchup links on the scoreboard page (week not played yet, "
                "or Yahoo changed the page). Rerun with --save-html and send the files."
            )

        matchups, players = [], []
        for idx, (_, a, b) in enumerate(links, 1):
            html = self.yw.get_html("/matchup", params={"week": week, "mid1": a, "mid2": b},
                                    save_as=f"matchup_week_{week}_{a}_vs_{b}.html")
            self._note_game_key(html)
            m, rows = parse_matchup_page(html, self.yw.league_id, week, self.game_key, idx)
            if self.current_week and week < self.current_week and m["status"] != records.FINAL:
                # A past week is over even if a player's game line looks odd.
                m["status"] = records.FINAL
                m["winner"] = records.winner(
                    {"name": m["team1"], "points": m["team1_points"]},
                    {"name": m["team2"], "points": m["team2_points"]})
            matchups.append(m)
            players.extend(rows)
            note = "" if m["status"] == records.FINAL else f", {m['status'].replace('_', ' ')}"
            print(f"  {m['team1']} {m['team1_points']} vs {m['team2']} {m['team2_points']}"
                  f" ({len(rows)} players{note})")
        return matchups, players
