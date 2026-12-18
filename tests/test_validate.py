"""Matchup status rules (records.py) and the data check (validate.py).

Run from the repo folder:  python -m unittest discover tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import records  # noqa: E402
import validate  # noqa: E402

TEAMS = [f"Team {c}" for c in "ABCDEFGHIJKL"]


def season(weeks=14, unplayed_week=None, playoff_games=4, old_format=False):
    """12 teams, round-robin-ish regular season, then a playoff week pulled before kickoff,
    shaped like the real league's week 15."""
    rows = []
    for w in range(1, weeks + 1):
        order = TEAMS[:1] + TEAMS[1:][w % 11:] + TEAMS[1:][:w % 11]
        for i in range(6):
            a, b = order[i], order[11 - i]
            pa, pb = 100.0 + i + w, 90.0 + i
            rows.append({"week": str(w), "matchup_index": str(i + 1), "team1": a, "team1_points": str(pa),
                         "team2": b, "team2_points": str(pb), "winner": a,
                         "status": "final", "is_playoffs": "0"})
    if unplayed_week:
        for i in range(playoff_games):
            rows.append({"week": str(unplayed_week), "matchup_index": str(i + 1),
                         "team1": TEAMS[2 * i], "team1_points": "0.0",
                         "team2": TEAMS[2 * i + 1], "team2_points": "0.0",
                         "winner": "TIE" if old_format else "",
                         "status": "not_started", "is_playoffs": "1"})
    if old_format:
        for r in rows:
            del r["status"], r["is_playoffs"]
    return rows


def checks(problems, severity=None):
    return sorted({p["check"] for p in problems if severity is None or p["severity"] == severity})


class MatchupStatusTests(unittest.TestCase):
    def starter(self, points, status):
        return {"was_starter": 1, "points": points, "game_status": status}

    def test_before_kickoff(self):
        rows = [self.starter(None, "Sun 1:00 pm @ Car"), self.starter(None, "Mon 8:15 pm vs Ind")]
        self.assertEqual(records.matchup_status(rows), records.NOT_STARTED)

    def test_part_way_through(self):
        rows = [self.starter(21.4, "Final W 34-10 vs Cle"), self.starter(None, "Sun 4:25 pm @ LAR")]
        self.assertEqual(records.matchup_status(rows), records.IN_PROGRESS)

    def test_all_games_over(self):
        rows = [self.starter(21.4, "Final W 34-10 vs Cle"), self.starter(0.0, "Final L 10-13 @ Sea"),
                {"was_starter": 0, "points": None, "game_status": "Sun 1:00 pm"}]  # bench doesn't matter
        self.assertEqual(records.matchup_status(rows), records.FINAL)

    def test_saved_page_without_game_lines(self):
        self.assertEqual(records.matchup_status([self.starter(12.0, "")]), records.FINAL)

    def test_no_winner_until_final(self):
        a, b = {"name": "A", "points": 0.0}, {"name": "B", "points": 0.0}
        self.assertEqual(records.winner(a, b, records.NOT_STARTED), "")
        self.assertEqual(records.winner(a, b, records.FINAL), "TIE")
        self.assertEqual(records.winner({"name": "A", "points": 99.0}, b), "A")

    def test_playoffs_start_when_teams_sit_out(self):
        rows = [{"week": w, "team1": t1, "team2": t2}
                for w, games in ((14, [("A", "B"), ("C", "D")]), (15, [("A", "B")]), (16, [("A", "C")]))
                for t1, t2 in games]
        records.mark_playoffs(rows)
        self.assertEqual([r["is_playoffs"] for r in rows], [0, 0, 1, 1])

    def test_playoff_start_week_wins_over_the_guess(self):
        rows = [{"week": str(w), "team1": "A", "team2": "B", "is_playoffs": "0"} for w in (14, 15, 17)]
        records.mark_playoffs(rows, 15)
        self.assertEqual([r["is_playoffs"] for r in rows], [0, 1, 1])

    def test_league_default_is_week_15(self):
        if not os.getenv("YAHOO_PLAYOFF_START_WEEK"):
            self.assertEqual(records.PLAYOFF_START_WEEK, 15)

    def test_counts_toward_record(self):
        self.assertTrue(records.counts_toward_record({"status": "final", "is_playoffs": "0"}))
        self.assertTrue(records.counts_toward_record({"status": "final", "is_playoffs": ""}))
        self.assertFalse(records.counts_toward_record({"status": "not_started", "is_playoffs": "0"}))
        self.assertFalse(records.counts_toward_record({"status": "final", "is_playoffs": 1}))


class ValidateTests(unittest.TestCase):
    def test_clean_season(self):
        problems = validate.check(season())
        self.assertEqual(checks(problems), ["all_good", "summary"])

    def test_unplayed_playoff_week_is_noted_not_counted(self):
        problems = validate.check(season(unplayed_week=15))
        self.assertEqual(checks(problems, "error"), [])
        self.assertEqual(checks(problems, "warning"), [])
        self.assertIn("not_final", checks(problems, "info"))
        self.assertIn("playoffs", checks(problems, "info"))

    def test_old_file_with_phantom_ties(self):
        # The bug: a playoff week pulled before kickoff, written as 0-0 ties.
        problems = validate.check(season(unplayed_week=15, old_format=True))
        self.assertIn("old_file", checks(problems, "warning"))
        self.assertNotIn("tie", checks(problems))
        # Old files have no playoff flag; the week with byes is taken as the playoffs.
        self.assertEqual(checks(problems, "error"), [])
        self.assertIn("playoffs", checks(problems, "info"))

    def test_playoff_week_from_setting(self):
        # Week 15 here has all 12 teams playing, so only the setting marks it as playoffs.
        rows = season(weeks=15)
        problems = validate.check(rows, playoff_start_week=15)
        self.assertIn("playoffs", checks(problems, "info"))
        self.assertEqual(checks(problems, "error"), [])

    def test_wrong_winner_and_real_tie(self):
        rows = season(weeks=2)
        rows[0]["winner"] = rows[0]["team2"]
        rows[1]["team2_points"] = rows[1]["team1_points"]
        rows[1]["winner"] = "TIE"
        problems = validate.check(rows)
        self.assertIn("wrong_winner", checks(problems, "error"))
        self.assertIn("tie", checks(problems, "warning"))

    def test_team_twice_and_uneven_games(self):
        rows = season(weeks=2)
        rows[-1]["team2"] = rows[-2]["team1"]
        problems = validate.check(rows)
        self.assertIn("team_twice", checks(problems, "error"))
        self.assertIn("missing_team", checks(problems, "error"))
        self.assertIn("games_played", checks(problems, "error"))

    def test_player_checks(self):
        m = [{"week": "1", "matchup_index": "1", "team1": "A", "team1_points": "30.0",
              "team2": "B", "team2_points": "12.0", "winner": "A", "status": "final", "is_playoffs": "0"}]

        def p(team, opp, name, slot, pts, key=None, team_key=None, status="Final W 1-0"):
            return {"week": "1", "team_name": team, "team_key": team_key or f"t.{team}",
                    "opponent_name": opp, "player_name": name, "player_key": key or name,
                    "roster_slot": slot, "was_starter": "0" if slot in ("BN", "IR") else "1",
                    "points": "" if pts is None else str(pts), "game_status": status}

        players = [
            p("A", "B", "QB1", "QB", 20.0), p("A", "B", "WR1", "WR", 10.0), p("A", "B", "Bench", "BN", 5.0),
            p("B", "A", "QB2", "QB", 12.0), p("B", "A", "WR2", "WR", 0.0),
        ]
        self.assertEqual(checks(validate.check(m, players)), ["all_good", "summary"])

        bad = [dict(r) for r in players]
        bad[4]["points"] = ""                # starter with no points in a final game
        bad[3]["points"] = "11.0"            # B's starters no longer add up to 12
        bad.append(p("B", "A", "QB1", "BN", 0.0))  # QB1 on both teams
        bad[0]["team_key"] = "t.B"           # A and B share a team key
        got = checks(validate.check(m, bad))
        for name in ("starter_no_points", "score_mismatch", "player_twice", "renamed_team"):
            self.assertIn(name, got)


if __name__ == "__main__":
    unittest.main()
