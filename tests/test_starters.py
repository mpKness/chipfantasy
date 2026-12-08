"""Starters CSV (actual vs projected) and the API parser's projection fields.

Run from the repo folder:  python -m unittest discover tests
"""
import csv
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import main  # noqa: E402
import yahoo_web as yw  # noqa: E402

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class StartersCsvTests(unittest.TestCase):
    def test_web_matchup_to_starters_csv(self):
        with open(os.path.join(HERE, "matchup_week_1_8_vs_1.html"), encoding="utf-8") as f:
            _, rows = yw.parse_matchup_page(f.read(), "199661", 1, "470", 1)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "starters.csv")
            n = main.write_starters_csv(rows, out)
            got = read_csv(out)
        self.assertEqual(n, 3)  # bench players left out
        self.assertEqual(list(got[0].keys()), main.STARTER_FIELDS)
        by_name = {r["player_name"]: r for r in got}
        self.assertEqual(set(by_name), {"Trevor Lawrence", "Ravens", "Lamar Jackson"})
        tl = by_name["Trevor Lawrence"]
        self.assertEqual((tl["projected_points"], tl["points"], tl["points_vs_projected"],
                          tl["beat_projection"]), ("17.42", "26.1", "8.68", "1"))
        self.assertEqual(by_name["Lamar Jackson"]["opponent_name"], "Brown Marks")

    def test_missing_projection_leaves_blanks(self):
        rows = [{"is_starter": 1, "player_name": "X", "points": 5.0, "projected_points": None}]
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "s.csv")
            main.write_starters_csv(rows, out)
            got = read_csv(out)[0]
        self.assertEqual((got["points_vs_projected"], got["beat_projection"]), ("", ""))

    def test_players_csv_has_projection_columns(self):
        rows = [{"is_starter": 0, "player_name": "Y", "points": 3.7, "projected_points": 9.96}]
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "p.csv")
            main.write_players_csv(rows, out)
            got = read_csv(out)[0]
        self.assertEqual((got["projected_points"], got["points_vs_projected"]), ("9.96", "-6.26"))


class ApiProjectionTests(unittest.TestCase):
    def test_player_projected_points_parsed(self):
        roster = {"fantasy_content": {"team": [[], {"roster": {"0": {"players": {
            "count": 1,
            "0": {"player": [
                [{"player_key": "470.p.33389"}, {"name": {"full": "Trevor Lawrence"}},
                 {"editorial_team_abbr": "Jax"}, {"primary_position": "QB"}],
                {"selected_position": [{"coverage_type": "week"}, {"position": "QB"}]},
                {"player_points": {"coverage_type": "week", "total": "26.10"},
                 "player_projected_points": {"coverage_type": "week", "total": "17.42"}},
            ]},
        }}}}]}}
        rows = main.parse_team_players_from_roster_stats(roster, 1, "Brown Marks", "470.l.199661.t.8")
        self.assertEqual((rows[0]["points"], rows[0]["projected_points"], rows[0]["is_starter"]),
                         (26.1, 17.42, 1))

    def test_team_projected_points_from_scoreboard(self):
        def team(key, name, pts, proj):
            return {"team": [[{"team_key": key}, {"name": name}],
                             {"team_points": {"total": pts},
                              "team_projected_points": {"total": proj}}]}
        sb = {"fantasy_content": {"league": [{}, {"scoreboard": {"0": {"matchups": {
            "0": {"matchup": {"0": {"teams": {
                "0": team("t.8", "Brown Marks", "103.50", "93.24"),
                "1": team("t.1", "Everyone is Dead", "97.16", "111.15"),
            }}}}}}}}]}}
        m = main.parse_scoreboard(sb, 1)[0]
        self.assertEqual((m["team1_projected"], m["team2_projected"]), (93.24, 111.15))


if __name__ == "__main__":
    unittest.main()
