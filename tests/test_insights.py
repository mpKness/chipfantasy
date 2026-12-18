"""Luck and lineup insight tests, on a tiny made-up 4-team league."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import insights  # noqa: E402

TEMPLATE = {"QB": 1, "RB": 1, "WR": 1, "W/R/T": 1}


def p(week, team, name, pos, slot, pts, game="Final W 20-10 vs X"):
    return {"week": str(week), "team_name": team, "player_name": name, "primary_pos": pos,
            "roster_slot": slot, "was_starter": "0" if slot in ("BN", "IR") else "1",
            "points": "" if pts is None else str(pts), "game_status": game}


def roster(week, team, qb, rb, wr, flex, bench=()):
    rows = [p(week, team, f"{team} QB", "QB", "QB", qb),
            p(week, team, f"{team} RB", "RB", "RB", rb),
            p(week, team, f"{team} WR", "WR", "WR", wr),
            p(week, team, f"{team} FX", "TE", "W/R/T", flex)]
    for name, pos, pts in bench:
        rows.append(p(week, team, name, pos, "BN", pts))
    return rows


def game(week, t1, p1, t2, p2):
    return {"week": str(week), "matchup_index": "1", "team1": t1, "team1_points": str(p1),
            "team2": t2, "team2_points": str(p2), "winner": t1 if p1 > p2 else t2}


class InsightTests(unittest.TestCase):
    def setUp(self):
        # Week scores: A 40, B 30, C 20, D 10 (wk1); A 15, B 35, C 25, D 45 (wk2).
        self.players = (
            roster(1, "A", 10, 10, 10, 10, bench=[("A bench RB", "RB", 25)])
            + roster(1, "B", 10, 10, 5, 5)
            + roster(1, "C", 5, 5, 5, 5, bench=[("C bench QB", "QB", 3)])
            + roster(1, "D", 4, 2, 2, 2)
            + roster(2, "A", 5, 5, 5, 0, bench=[("A bench WR", "WR", 30)])
            + roster(2, "B", 10, 10, 10, 5)
            + roster(2, "C", 10, 5, 5, 5)
            + roster(2, "D", 15, 10, 10, 10)
            # Week 3 isn't over: a game still to play.
            + [p(3, "A", "A QB", "QB", "QB", 3, game="Sun 1:00 pm vs Mia")]
        )
        self.matchups = [
            game(1, "A", 40, "D", 10), game(1, "B", 30, "C", 20),
            game(2, "A", 15, "B", 35), game(2, "C", 25, "D", 45),
            game(3, "A", 3, "C", 0),
        ]
        self.teams, self.lineups, self.schedules, self.positions, self.template = \
            insights.build(self.matchups, self.players)
        self.team = {t["team_name"]: t for t in self.teams}
        self.week = {(r["week"], r["team_name"]): r for r in self.lineups}

    def test_skips_playoff_and_unfinished_games(self):
        m = self.matchups + [
            game(4, "A", 50, "B", 40),                                    # 1 game: playoff week (C, D off)
            dict(game(5, "A", 50, "B", 40), is_playoffs="1"),
            dict(game(5, "C", 50, "D", 40), is_playoffs="1"),
            dict(game(6, "A", 10, "B", 5), status="in_progress"),
            dict(game(6, "C", 10, "D", 5), status="in_progress"),
        ]
        weeks = {4, 5, 6, 1, 2}
        self.assertEqual(sorted({g[0] for g in insights.load_games(m, weeks)}), [1, 2])

    def test_template_and_finished_weeks(self):
        self.assertEqual(self.template, TEMPLATE)
        self.assertEqual(sorted({r["week"] for r in self.lineups}), [1, 2])

    def test_best_lineup_uses_bench_in_flex_and_fixed_slots(self):
        a1 = self.week[(1, "A")]
        # Bench RB 25 takes the RB slot, the old RB (10) moves to flex over the TE (10): +15.
        self.assertEqual((a1["optimal_points"], a1["points_left"]), (55.0, 15.0))
        self.assertEqual(a1["worst_call"], "Started A RB (10) over A bench RB (25)")
        # C's bench QB scored less than the starter: nothing left on the bench.
        self.assertEqual(self.week[(1, "C")]["points_left"], 0)
        self.assertEqual(self.week[(1, "C")]["worst_call"], "")

    def test_lost_to_lineup(self):
        a2 = self.week[(2, "A")]
        # Started 15, bench WR 30 replaces the 0 flex: 45 > B's 35.
        self.assertEqual((a2["result"], a2["optimal_points"], a2["lost_to_lineup"]), ("L", 45.0, 1))
        self.assertEqual(self.team["A"]["losses_lineup_cost"], 1)
        self.assertEqual(self.team["A"]["bench_points_lost"], 45.0)

    def test_best_lineup_record_and_worst_manager(self):
        a = self.team["A"]
        # A went 1-1; with the best lineup 2-0.
        self.assertEqual((a["best_lineup_wins"], a["best_lineup_losses"], a["wins_left_on_bench"]), (2, 0, 1.0))
        # Both teams at their best in wk2: A 45 vs B 35 (B's bench was empty).
        self.assertEqual(self.week[(2, "A")]["both_best_result"], "W")
        self.assertEqual(a["worst_manager_rank"], 1)

    def test_recap(self):
        grades = [{"team": "A", "grade": "B+", "draft_score": "10"}, {"team": "B", "grade": "A", "draft_score": "50"}]
        moves = [{"team": "A", "total_value": "40", "best_move": "added X"}, {"team": "B", "total_value": "-5"}]
        weeks = {r["week"] for r in self.lineups}
        recap = {r["team_name"]: r for r in insights.recap_rows(
            self.teams, self.lineups, self.players, weeks, grades=grades, moves_teams=moves)}
        a = recap["A"]
        self.assertEqual((a["standing"], a["draft_rank"], a["moves_rank"], a["best_move"]), (2, 2, 1, "added X"))
        self.assertTrue(a["mvp"].startswith("A QB") or a["mvp"].startswith("A RB"))
        self.assertIn("would have been 2-0 with the best lineup", a["summary"])
        self.assertEqual(a["best_week"], "Wk 1: 40 vs D (W)")
        self.assertEqual(recap["B"]["standing"], 1)

    def test_rank_ties_share(self):
        rows = [{"team_name": "A", "x": 0}, {"team_name": "B", "x": 0}, {"team_name": "C", "x": 5}]
        self.assertEqual(insights._rank(rows, "x", reverse=False), {"A": 1, "B": 1, "C": 3})

    def test_all_play_and_luck(self):
        a = self.team["A"]
        # Wk1 A beat all 3, wk2 beat none.
        self.assertEqual((a["all_play_wins"], a["all_play_losses"]), (3, 3))
        self.assertEqual(a["expected_wins"], 1.0)
        self.assertEqual(a["luck"], 0.0)
        # C: 20 then 25. Wk1 beat D, wk2 beat A: 2 of 6, expected 0.67, won 0.
        c = self.team["C"]
        self.assertEqual((c["wins"], c["expected_wins"], c["luck"]), (0, 0.67, -0.67))
        self.assertEqual(self.teams[-1]["team_name"], "C")

    def test_schedule_swap(self):
        recs = {(r["team_name"], r["schedule_of"]): (r["wins"], r["losses"]) for r in self.schedules}
        # C with B's schedule: wk1 B played C, so C plays B (20 vs 30, L); wk2 B played A (25 vs 15, W).
        self.assertEqual(recs[("C", "B")], (1, 1))
        self.assertEqual(recs[("C", "C")], (0, 2))
        self.assertEqual(sum(r["actual"] for r in self.schedules), 4)

    def test_close_high_low(self):
        b = self.team["B"]
        self.assertEqual(b["high_score_weeks"], 0)
        self.assertEqual(self.team["A"]["high_score_weeks"], 1)
        self.assertEqual(self.team["D"]["low_score_weeks"], 1)
        self.assertEqual(b["close_wins"], 0)

    def test_positions(self):
        qb = {r["team_name"]: r for r in self.positions if r["position"] == "QB"}
        # D: 4 + 15 over 2 weeks.
        self.assertEqual(qb["D"]["points_per_week"], 9.5)
        self.assertEqual((qb["B"]["rank"], qb["D"]["rank"]), (1, 2))
        self.assertAlmostEqual(sum(r["vs_league"] for r in qb.values()), 0, places=1)



class SourceAndTradeTests(unittest.TestCase):
    def r(self, week, team, pid, pts, slot="RB"):
        return {"week": str(week), "team_name": team, "player_key": f"470.p.{pid}", "player_name": f"P{pid}",
                "primary_pos": "RB", "roster_slot": slot, "was_starter": "0" if slot == "BN" else "1",
                "points": str(pts)}

    def test_sources(self):
        players = [self.r(1, "A", 1, 10), self.r(1, "A", 2, 5), self.r(2, "A", 1, 10),
                   self.r(2, "A", 3, 7), self.r(2, "A", 4, 3), self.r(2, "A", 2, 1, slot="BN")]
        picks = [{"fantasy_team": "A", "player_id": "1", "is_keeper": "0", "player_name": "P1"},
                 {"fantasy_team": "A", "player_id": "2", "is_keeper": "1", "player_name": "P2"},
                 {"fantasy_team": "A", "player_id": "9", "is_keeper": "0", "player_name": "P9"}]
        moves = [{"team": "A", "type": "add", "week": "2", "player_id": "3"},
                 {"team": "A", "type": "trade_in", "week": "2", "player_id": "4"}]
        (a,) = insights.source_rows(players, {1, 2}, picks, moves)
        self.assertEqual((a["draft_points"], a["keeper_points"], a["pickup_points"], a["trade_points"]),
                         (20.0, 5.0, 7.0, 3.0))
        self.assertEqual((a["drafted_players"], a["drafted_still_rostered"]), (3, 2))
        self.assertEqual(a["top_pickup"], "P3 (7.0)")

    def test_trade_sides(self):
        moves = [
            {"txn_id": "7", "date": "2026-10-01 10:00", "week": "5", "team": "A", "type": "trade_in",
             "player_name": "X", "value_for_team": "30"},
            {"txn_id": "7", "date": "2026-10-01 10:00", "week": "5", "team": "B", "type": "trade_out",
             "player_name": "X", "value_for_team": "-30"},
            {"txn_id": "7", "date": "2026-10-01 10:00", "week": "5", "team": "B", "type": "trade_in",
             "player_name": "Y", "value_for_team": "12"},
            {"txn_id": "7", "date": "2026-10-01 10:00", "week": "5", "team": "B", "type": "trade_in",
             "player_name": "Z", "value_for_team": "-2"},
        ]
        (t,) = insights.trade_rows(moves)
        self.assertEqual((t["team_a"], t["team_a_got"], t["team_b"], t["team_b_got"]), ("A", "X", "B", "Y, Z"))
        self.assertEqual((t["winner"], t["margin"]), ("A", 20.0))


if __name__ == "__main__":
    unittest.main()
