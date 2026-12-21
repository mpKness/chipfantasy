"""Playoff bracket and what-if seeding tests, on a made-up 12-team league."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import playoffs  # noqa: E402

TEAMS = [f"T{i:02d}" for i in range(1, 13)]  # T01 ends up the 1 seed, T12 the 12th


def game(week, t1, p1, t2, p2, status="final", idx=1):
    return {"week": str(week), "matchup_index": str(idx), "team1": t1, "team1_points": str(p1),
            "team2": t2, "team2_points": str(p2), "status": status,
            "is_playoffs": "1" if week >= 15 else "0"}


def regular_season():
    """Two weeks where the better-numbered team always wins: seeds follow the names."""
    rows = []
    for week in (1, 2):
        for i in range(6):
            hi, lo = TEAMS[i], TEAMS[11 - i] if week == 1 else TEAMS[i + 6]
            rows.append(game(week, hi, 120 - i, lo, 80 + i, idx=i + 1))
    return rows


class SeedTests(unittest.TestCase):
    def test_wins_then_points(self):
        seeds = playoffs.standings(regular_season())
        self.assertEqual([t["team_name"] for t in seeds], TEAMS)
        self.assertEqual((seeds[0]["wins"], seeds[0]["losses"]), (2, 0))

    def test_playoff_and_unfinished_games_dont_count(self):
        m = regular_season() + [game(3, "T12", 200, "T01", 0, status="in_progress"),
                                game(15, "T12", 200, "T01", 0)]
        seeds = playoffs.standings(m)
        self.assertEqual(seeds[-1]["team_name"], "T12")
        self.assertEqual(seeds[-1]["wins"], 0)

    def test_tie_goes_to_head_to_head_then_points(self):
        # A and B both 2-1; B beat A, so B is seeded first despite far fewer points.
        m = [game(1, "A", 200, "C", 100), game(1, "B", 90, "D", 95),
             game(2, "A", 100, "B", 101), game(2, "C", 110, "D", 70),
             game(3, "A", 150, "D", 60), game(3, "B", 80, "C", 75)]
        seeds = playoffs.standings(m)
        self.assertEqual([(t["team_name"], t["wins"]) for t in seeds[:2]], [("B", 2), ("A", 2)])
        self.assertEqual([t["team_name"] for t in playoffs.standings(m, tiebreak="points")][:2], ["A", "B"])
        # C and D are both 1-2 and C beat D.
        self.assertEqual([t["team_name"] for t in seeds[2:]], ["C", "D"])

    def test_three_way_tie_uses_record_among_tied_teams(self):
        # A, B, C all 2-2. Among themselves: A 2-0, B 1-1, C 0-2.
        m = [game(1, "A", 90, "B", 80), game(1, "C", 100, "X", 90),
             game(2, "A", 90, "C", 80), game(2, "B", 100, "X", 90),
             game(3, "B", 90, "C", 80), game(3, "A", 50, "X", 90),
             game(4, "A", 50, "Y", 90), game(4, "C", 200, "Y", 90),
             game(5, "B", 50, "Y", 90)]
        seeds = [t["team_name"] for t in playoffs.standings(m) if t["team_name"] in "ABC"]
        self.assertEqual(seeds, ["A", "B", "C"])

    def test_first_round(self):
        self.assertEqual(playoffs.first_round(6), [(1, None), (2, None), (3, 6), (4, 5)])
        self.assertEqual(playoffs.first_round(4), [(1, 4), (2, 3)])
        self.assertEqual(playoffs.first_round(8), [(1, 8), (2, 7), (3, 6), (4, 5)])


class BracketTests(unittest.TestCase):
    def six_team_playoffs(self):
        return regular_season() + [
            # Week 15: quarterfinals (3v6, 4v5) + consolation; 1, 2, 7, 8 off.
            game(15, "T03", 100, "T06", 110, idx=1), game(15, "T04", 120, "T05", 90, idx=2),
            game(15, "T09", 80, "T12", 85, idx=3), game(15, "T10", 70, "T11", 75, idx=4),
            # Week 16: semifinals + 5th place.
            game(16, "T01", 130, "T06", 90, idx=1), game(16, "T02", 95, "T04", 101, idx=2),
            game(16, "T03", 99, "T05", 98, idx=3),
            # Week 17: final + 3rd place.
            game(17, "T01", 111, "T04", 112, idx=1), game(17, "T02", 100, "T06", 100, idx=2),
        ]

    def test_guesses_six_teams_from_byes(self):
        games, teams, n = playoffs.build(self.six_team_playoffs())
        self.assertEqual(n, 6)

    def test_guesses_eight_teams(self):
        m = regular_season() + [game(15, TEAMS[i], 100 + i, TEAMS[7 - i], 90, idx=i + 1) for i in range(4)]
        _games, _teams, n = playoffs.build(m)
        self.assertEqual(n, 8)

    def test_rounds_and_results(self):
        games, teams, n = playoffs.build(self.six_team_playoffs(), playoff_teams=6)
        rounds = [(g["week"], g["round"], g["team1"], g["team2"], g["winner"]) for g in games]
        self.assertIn((15, "Quarterfinal", "T03", "T06", "T06"), rounds)
        self.assertIn((15, "Bye", "T01", "", "T01"), rounds)
        self.assertIn((15, "Consolation", "T09", "T12", "T12"), rounds)
        self.assertIn((16, "Semifinal", "T02", "T04", "T04"), rounds)
        self.assertIn((16, "5th place", "T03", "T05", "T03"), rounds)
        self.assertIn((17, "Championship", "T01", "T04", "T04"), rounds)
        # 3rd place tie: the higher seed wins.
        self.assertIn((17, "3rd place", "T02", "T06", "T02"), rounds)
        result = {t["team_name"]: t["playoff_result"] for t in teams}
        self.assertEqual(result["T04"], "Champion")
        self.assertEqual(result["T01"], "Runner-up")
        self.assertEqual(result["T02"], "3rd")
        self.assertEqual(result["T06"], "4th")
        self.assertEqual(result["T03"], "5th")
        self.assertEqual(result["T05"], "6th")
        self.assertEqual(result["T07"], "Missed playoffs")

    def test_in_progress_keeps_teams_alive(self):
        m = regular_season() + [game(15, "T03", 50, "T06", 20, status="in_progress", idx=1),
                                game(15, "T04", 120, "T05", 90, idx=2)]
        games, teams, _n = playoffs.build(m, playoff_teams=6)
        result = {t["team_name"]: t["playoff_result"] for t in teams}
        self.assertEqual(result["T03"], "Still alive")
        self.assertEqual(result["T05"], "Lost in quarterfinal")
        qf = next(g for g in games if g["team1"] == "T03")
        self.assertEqual(qf["winner"], "")

    def test_projected_before_playoffs(self):
        games, _teams, n = playoffs.build(regular_season(), playoff_teams=6)
        self.assertEqual([(g["round"], g["team1"], g["team2"], g["status"]) for g in games], [
            ("Bye", "T01", "", "projected"), ("Bye", "T02", "", "projected"),
            ("Quarterfinal", "T03", "T06", "projected"), ("Quarterfinal", "T04", "T05", "projected"),
        ])


class WhatIfTests(unittest.TestCase):
    def luck(self):
        # T07 has the best all-play and best-lineup numbers, T06 the worst.
        rows = []
        for i, t in enumerate(TEAMS):
            good = {"T07": 30, "T06": -30}.get(t, 0)
            rows.append({"team_name": t, "expected_wins": str(10 - i * 0.5 + good / 10),
                         "best_lineup_wins": str(10 - i + good // 10), "best_lineup_ties": "0",
                         "both_best_wins": str(10 - i + good // 10), "both_best_ties": "0",
                         "schedule_avg_wins": str(10 - i * 0.5 + good / 10)})
        return rows

    def test_robbed_and_lucky(self):
        _games, teams, _n = playoffs.build(regular_season(), self.luck(), playoff_teams=6)
        t = {r["team_name"]: r for r in teams}
        self.assertEqual(t["T07"]["verdict"], "Robbed")
        self.assertEqual(t["T07"]["made_playoffs"], 0)
        self.assertLessEqual(t["T07"]["all_play_seed"], 2)
        self.assertEqual(t["T06"]["verdict"], "Lucky")
        self.assertEqual(t["T01"]["verdict"], "Earned it")
        self.assertEqual(t["T12"]["verdict"], "Fair")
        self.assertEqual(t["T01"]["scenarios_in"], 5)

    def test_points_only_without_luck(self):
        _games, teams, _n = playoffs.build(regular_season(), None, playoff_teams=6)
        self.assertEqual(teams[0]["points_seed"], 1)
        self.assertNotIn("all_play_seed", teams[0])


class CliTests(unittest.TestCase):
    def test_writes_both_csvs(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            m = os.path.join(d, "m.csv")
            playoffs.write_csv(regular_season(), list(regular_season()[0]), m)
            b, w = os.path.join(d, "b.csv"), os.path.join(d, "w.csv")
            playoffs.main(["--matchups-csv", m, "--luck-csv", os.path.join(d, "none.csv"),
                           "--bracket-out", b, "--whatif-out", w, "--playoff-teams", "6"])
            self.assertEqual(len(playoffs.read_csv(w)), 12)
            self.assertEqual(len(playoffs.read_csv(b)), 4)


if __name__ == "__main__":
    unittest.main()
