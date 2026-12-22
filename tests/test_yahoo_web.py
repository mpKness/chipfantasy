"""Parser tests against trimmed copies of the real Yahoo league pages.

Run from the repo folder:  python -m unittest discover tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import yahoo_web as yw  # noqa: E402

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def fixture(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


class ScoreboardTests(unittest.TestCase):
    def setUp(self):
        self.html = fixture("scoreboard_week_1.html")

    def test_links_in_order_without_duplicates(self):
        self.assertEqual(yw.parse_scoreboard_links(self.html, 1), [
            (1, "8", "1"), (1, "2", "10"), (1, "3", "9"),
            (1, "4", "7"), (1, "5", "6"), (1, "11", "12"),
        ])

    def test_wrong_week_filtered_out(self):
        self.assertEqual(yw.parse_scoreboard_links(self.html, 2), [])

    def test_game_key_and_weeks(self):
        self.assertEqual(yw.find_game_key(self.html, "199661"), "470")
        self.assertEqual(yw.parse_season_weeks(self.html), [1, 2, 17])


class MatchupTests(unittest.TestCase):
    def setUp(self):
        self.m, self.rows = yw.parse_matchup_page(
            fixture("matchup_week_1_8_vs_1.html"), "199661", 1, "470", 1)

    def test_matchup_row(self):
        self.assertEqual(self.m, {
            "week": 1, "matchup_index": 1,
            "team1": "Brown Marks", "team1_key": "470.l.199661.t.8", "team1_points": 103.5,
            "team1_projected": 93.24,
            "team2": "Everyone is Dead", "team2_key": "470.l.199661.t.1", "team2_points": 97.16,
            "team2_projected": 111.15,
            "winner": "Brown Marks", "status": "final",
            "team1_manager": "Michael", "team2_manager": "Charles",
        })

    def test_players(self):
        mine = [r for r in self.rows if r["team_name"] == "Brown Marks"]
        theirs = [r for r in self.rows if r["team_name"] == "Everyone is Dead"]
        self.assertEqual([r["player_name"] for r in mine],
                         ["Trevor Lawrence", "Ravens", "MarShawn Lloyd", "Jacory Croskey-Merritt"])
        # Right side has an empty DEF slot in this fixture, so it's skipped.
        self.assertEqual([r["player_name"] for r in theirs],
                         ["Lamar Jackson", "Alec Pierce", "Jordan Addison"])

        lamar = theirs[0]
        self.assertEqual(lamar["player_key"], "470.p.31002")
        self.assertEqual(lamar["nfl_team"], "Bal")
        self.assertEqual(lamar["primary_pos"], "QB")  # not the "IR" status tag
        self.assertEqual(lamar["roster_slot"], "QB")
        self.assertEqual(lamar["was_starter"], 1)
        self.assertEqual(lamar["points"], 24.96)
        self.assertEqual(lamar["opponent_name"], "Brown Marks")
        self.assertEqual(lamar["projected_points"], 18.71)
        self.assertEqual(mine[0]["projected_points"], 17.42)  # Trevor Lawrence, left side

        ravens = mine[1]
        self.assertEqual((ravens["player_key"], ravens["primary_pos"], ravens["points"],
                          ravens["projected_points"]),
                         ("470.p.100033", "DEF", 7.0, 6.36))

        addison = theirs[2]
        self.assertEqual((addison["roster_slot"], addison["was_starter"], addison["points"]),
                         ("BN", 0, 0.0))

    def test_manager_names(self):
        self.assertEqual((self.m["team1_manager"], self.m["team2_manager"]), ("Michael", "Charles"))

    def test_manager_name_missing_is_blank(self):
        html = fixture("matchup_week_1_8_vs_1.html").replace('<span class="user-id">Michael</span>', "")
        m, _ = yw.parse_matchup_page(html, "199661", 1, "470", 1)
        self.assertEqual((m["team1_manager"], m["team2_manager"]), ("", "Charles"))

    def test_header_missing_falls_back_to_total_row(self):
        html = fixture("matchup_week_1_8_vs_1.html").replace(
            '<td class="Fz-xxl Ta-end">103.50</td>', "").replace(
            '<td class="Fz-xxl Ta-start">97.16</td>', "")
        m, _ = yw.parse_matchup_page(html, "199661", 1, "470", 1)
        self.assertEqual((m["team1_points"], m["team2_points"]), (103.5, 97.16))

    def test_header_projection_missing_falls_back_to_total_row(self):
        html = fixture("matchup_week_1_8_vs_1.html").replace(
            '<th class="Fz-xxs">Orig Proj</th>', '<th class="Fz-xxs"></th>')
        m, _ = yw.parse_matchup_page(html, "199661", 1, "470", 1)
        self.assertEqual((m["team1_projected"], m["team2_projected"]), (93.24, 111.15))



class PastSeasonMatchupTests(unittest.TestCase):
    """A past season's matchup page (/2025/f1/<league>/matchup): the player name link has
    no data-ys-playerid, and there's no "GB - QB" line under the name."""

    def setUp(self):
        self.m, self.rows = yw.parse_matchup_page(
            fixture("matchup_2025_week_16_5_vs_4.html"), "418123", 16, "461", 1)
        self.by_name = {r["player_name"]: r for r in self.rows}

    def test_matchup(self):
        self.assertEqual((self.m["team1"], self.m["team1_points"], self.m["team2"], self.m["team2_points"]),
                         ("Team Five", 103.78, "Team Four", 128.8))
        self.assertEqual(self.m["winner"], "Team Four")
        self.assertEqual((self.m["team1_manager"], self.m["team2_manager"]), ("Manager Five", "Manager Four"))

    def test_every_player_is_read(self):
        self.assertEqual(len(self.rows), 10)
        self.assertEqual(sum(r["was_starter"] for r in self.rows), 6)

    def test_ids_without_data_attribute(self):
        self.assertEqual(self.by_name["Jordan Love"]["player_key"], "461.p.32696")  # video link
        self.assertEqual(self.by_name["Drake Maye"]["player_key"], "461.p.40881")   # points link
        self.assertEqual(self.by_name["Titans"]["player_key"], "461.p.100010")      # defense

    def test_team_from_game_link_and_position_from_slot(self):
        love, maye = self.by_name["Jordan Love"], self.by_name["Drake Maye"]
        self.assertEqual((love["nfl_team"], love["primary_pos"]), ("GB", "QB"))     # "@ Chi": away team
        self.assertEqual(maye["nfl_team"], "NE")
        self.assertEqual(self.by_name["Dalton Schultz"]["nfl_team"], "Hou")        # "vs LV": home team
        titans = self.by_name["Titans"]
        self.assertEqual((titans["nfl_team"], titans["primary_pos"]), ("Ten", "DEF"))
        steelers = self.by_name["Steelers"]  # on the bench, still a defense
        self.assertEqual((steelers["roster_slot"], steelers["primary_pos"]), ("BN", "DEF"))
        # A bench player's position isn't on the page; injuries.fill_player_details adds it.
        self.assertEqual(self.by_name["Rico Dowdle"]["primary_pos"], "")
        self.assertEqual(self.by_name["Rico Dowdle"]["points"], 6.3)


if __name__ == "__main__":
    unittest.main()
