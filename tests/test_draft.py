"""Draft grading tests. Fixtures are copies of the real Bottle Drop pages (2026-12-08).

Run from the repo folder:  python -m unittest discover tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import draft  # noqa: E402

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def fixture(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


class DraftResultsParseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.picks = draft.parse_draft_results(fixture("draftresults.html"))

    def test_every_pick_in_order(self):
        self.assertEqual(len(self.picks), 192)  # 16 rounds x 12 teams
        self.assertEqual([p["overall_pick"] for p in self.picks], list(range(1, 193)))
        self.assertEqual(len({p["fantasy_team"] for p in self.picks}), 12)

    def test_first_pick(self):
        p = self.picks[0]
        self.assertEqual((p["round"], p["round_pick"]), (1, 1))
        self.assertEqual(p["player_name"], "Ja'Marr Chase")
        self.assertEqual((p["player_id"], p["nfl_team"], p["position"]), ("33393", "Cin", "WR"))
        self.assertEqual(p["fantasy_team"], "Maybe F is for Fox")
        self.assertEqual(p["is_keeper"], 0)

    def test_keepers_flagged(self):
        gibbs = self.picks[9]
        self.assertEqual(gibbs["player_name"], "Jahmyr Gibbs")
        self.assertEqual(gibbs["is_keeper"], 1)
        self.assertEqual(sum(p["is_keeper"] for p in self.picks), 12)

    def test_defense_has_team_but_no_id(self):
        rams = self.picks[100]
        self.assertEqual((rams["round"], rams["round_pick"]), (9, 5))
        self.assertEqual((rams["player_name"], rams["position"], rams["nfl_team"]),
                         ("Rams", "DEF", "LAR"))
        self.assertEqual(rams["player_id"], "")
        self.assertEqual(draft._player_key(rams), ("DEF", "LAR"))

    def test_team_names_with_entities(self):
        self.assertEqual(self.picks[7]["fantasy_team"], "Henry’s Chuba & Skatty’s Fatty")


class PlayersPageParseTests(unittest.TestCase):
    def test_offense(self):
        rows = draft.parse_players_page(fixture("players_O_season.html"))
        self.assertEqual(rows[0], {"player_id": "40059", "player_name": "Jahmyr Gibbs",
                                   "nfl_team": "Det", "position": "RB", "games": 12,
                                   "points": 325.4})
        self.assertEqual(rows[1]["position"], "QB")

    def test_defense(self):
        rows = draft.parse_players_page(fixture("players_DEF_season.html"))
        self.assertEqual((rows[0]["player_name"], rows[0]["nfl_team"], rows[0]["points"]),
                         ("Vikings", "Min", 135.0))
        self.assertEqual(draft._player_key(rows[0]), ("DEF", "MIN"))

    def test_page_without_table(self):
        self.assertEqual(draft.parse_players_page("<html><body>nothing</body></html>"), [])


def _player(pos, pts):
    return {"position": pos, "points": pts}


class ScoringTests(unittest.TestCase):
    def test_replacement_level_with_flex(self):
        # 2 teams, 1 RB + 1 WR + 1 flex each. Starters: RB 100, 90; WR 80, 70;
        # flex goes to the next best: RB 60 and WR 55. Replacement = next one down.
        players = [_player("RB", p) for p in (100, 90, 60, 50, 10)] + \
                  [_player("WR", p) for p in (80, 70, 55, 40)]
        levels = draft.replacement_levels(players, teams=2, starters={"RB": 1, "WR": 1},
                                          flex={"W/R/T": (1, ("RB", "WR"))})
        self.assertEqual(levels, {"RB": 50, "WR": 40})

    def test_decreasing_fit(self):
        self.assertEqual(draft.decreasing_fit([10, 8, 9, 3]), [10, 8.5, 8.5, 3])
        self.assertEqual(draft.decreasing_fit([1, 2, 3]), [2, 2, 2])

    def _picks(self):
        # Two teams, snake order: A, B, B, A. Team B found the late-round gem.
        rows = [("A", "RB", "1", 150), ("B", "RB", "2", 40), ("B", "WR", "3", 160),
                ("A", "WR", "4", 20)]
        picks = []
        for i, (team, pos, pid, _) in enumerate(rows, 1):
            picks.append({"overall_pick": i, "round": (i + 1) // 2, "round_pick": 1 + (i + 1) % 2,
                          "fantasy_team": team, "player_name": f"P{pid}", "player_id": pid,
                          "position": pos, "nfl_team": "X", "is_keeper": 0})
        points = {pid: {"points": pts, "games": 12} for _, _, pid, pts in rows}
        return draft.score_picks(picks, points, {"RB": 50, "WR": 50})

    def test_pick_scores(self):
        picks = self._picks()
        self.assertEqual([p["vor"] for p in picks], [100, -10, 110, -30])
        self.assertEqual([p["value"] for p in picks], [100, 0, 110, 0])  # floored at waiver level
        self.assertEqual([p["expected_value"] for p in picks], [100, 55, 55, 0])
        self.assertEqual([p["surplus"] for p in picks], [0, -55, 55, 0])
        self.assertEqual([p["value_rank"] for p in picks], [2, 3, 1, 4])

    def test_team_grades(self):
        grades = draft.grade_teams(self._picks())
        self.assertEqual([g["team"] for g in grades], ["A", "B"])  # tie: A 0, B 0
        self.assertEqual([g["draft_score"] for g in grades], [0, 0])

    def test_keepers_left_out_by_default(self):
        picks = self._picks()
        picks[2]["is_keeper"] = 1  # B's gem was a keeper
        by_team = {g["team"]: g for g in draft.grade_teams(picks)}
        self.assertEqual(by_team["B"]["draft_score"], -55)
        self.assertEqual(by_team["B"]["keeper_surplus"], 55)
        with_k = {g["team"]: g for g in draft.grade_teams(picks, include_keepers=True)}
        self.assertEqual(with_k["B"]["draft_score"], 0)


if __name__ == "__main__":
    unittest.main()
