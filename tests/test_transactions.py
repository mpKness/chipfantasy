"""Transaction value tests. The page fixture is rows copied from the real
Bottle Drop Transactions page (2026-12-08).

Run from the repo folder:  python -m unittest discover tests
"""
import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import transactions as tx  # noqa: E402

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def fixture(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


class ParsePageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = tx.parse_transactions_page(fixture("transactions_page.html"))

    def test_counts_newest_first(self):
        self.assertEqual([r["kind"] for r in self.rows],
                         ["add/drop", "add/drop", "add/drop", "add/drop", "trade"])
        self.assertEqual(self.rows[0]["when"], "Dec 6, 10:11 am")

    def test_add_and_drop(self):
        r = self.rows[0]
        self.assertEqual((r["team_id"], r["team"]), ("5", "Giving Zay his Flowers"))
        add, drop = r["moves"]
        self.assertEqual((add["action"], add["player_id"], add["player_name"], add["position"],
                          add["source"]), ("add", "32018", "Ty Johnson", "RB", "Free Agent"))
        self.assertEqual((drop["action"], drop["player_name"], drop["source"]),
                         ("drop", "Tre Tucker", "To Waivers"))

    def test_defense_id_and_waiver(self):
        add, drop = self.rows[1]["moves"]
        self.assertEqual(add["source"], "Waiver")
        self.assertEqual((drop["player_id"], drop["position"]), ("100019", "DEF"))

    def test_single_add_and_single_drop(self):
        self.assertEqual([m["action"] for m in self.rows[2]["moves"]], ["add"])
        only = self.rows[3]["moves"]
        self.assertEqual([(m["action"], m["player_name"], m["position"]) for m in only],
                         [("drop", "Malik Washington", "WR")])
        self.assertEqual(self.rows[3]["team"], "Henry’s Chuba & Skatty’s Fatty")

    def test_trade(self):
        t = self.rows[4]
        self.assertEqual([(m["player_name"], m["to_team_id"], m["to_team"]) for m in t["moves"]],
                         [("Tucker Kraft", "8", "Brown Marks"),
                          ("Trevor Lawrence", "4", "Olave To See It")])


class WeekTests(unittest.TestCase):
    def test_week1_monday(self):
        self.assertEqual(str(tx.week1_monday(2026)), "2026-09-14")

    def test_move_week(self):
        def wk(m, d):
            return tx.move_week(datetime(2026, m, d, 12), 2026)
        self.assertEqual(wk(9, 7), 1)    # before the season
        self.assertEqual(wk(9, 14), 1)   # Monday night of week 1
        self.assertEqual(wk(9, 15), 2)   # Tuesday after: next week
        self.assertEqual(wk(12, 1), 13)
        self.assertEqual(wk(12, 7), 13)

    def test_year_rollover(self):
        self.assertEqual(tx.parse_when("Jan 3, 9:00 am", 2026).year, 2027)
        self.assertEqual(tx.parse_when("Dec 6, 10:11 am", 2026), datetime(2026, 12, 6, 10, 11))


def row(week, team, pid, pts, slot="WR", pos="WR", proj=10, status="Final W 20-17"):
    return {"week": week, "team_name": f"Team {team}", "team_key": f"470.l.199661.t.{team}",
            "player_key": f"470.p.{pid}", "player_name": f"P{pid}", "primary_pos": pos,
            "roster_slot": slot, "was_starter": 0 if slot in ("BN", "IR") else 1,
            "points": pts, "projected_points": proj, "game_status": status}


class ScoringTests(unittest.TestCase):
    """Two teams, five weeks. Player 1 is picked up by team 1 in week 2,
    dropped in week 4 and grabbed by team 2. Player 2 is traded 2 -> 1 in week 3."""

    def setUp(self):
        rows = []
        for w in range(1, 6):
            rows.append(row(w, 2, 9, 10))  # filler so every week has points
        rows += [row(2, 1, 1, 20), row(3, 1, 1, 5, slot="BN"),       # pickup: 1 start
                 row(4, 2, 1, 30), row(5, 2, 1, 0, status="Sun 1:00 pm")]  # rival; wk5 pending
        rows += [row(1, 2, 2, 12, pos="RB", slot="RB"), row(2, 2, 2, 12, pos="RB", slot="RB"),
                 row(3, 1, 2, 18, pos="RB", slot="RB"), row(4, 1, 2, 8, pos="RB", slot="BN")]
        self.weeks, self.roster, self.names = tx.load_rosters(rows)
        self.levels = {"WR": 10.0, "RB": 9.0}
        txns = [
            {"txn_id": 1, "kind": "add/drop", "when": "Sep 16, 4:00 am", "team_id": "1",
             "team": "Team 1", "moves": [{"action": "add", "source": "Waiver", "player_id": "1",
                                          "player_name": "P1", "nfl_team": "", "position": "WR"}]},
            {"txn_id": 2, "kind": "trade", "when": "Sep 23, 4:00 am", "team_id": "", "team": "",
             "moves": [{"action": "trade", "source": "Trade", "player_id": "2",
                        "player_name": "P2", "nfl_team": "", "position": "RB",
                        "to_team_id": "1", "to_team": "Team 1"}]},
            {"txn_id": 3, "kind": "add/drop", "when": "Sep 30, 4:00 am", "team_id": "1",
             "team": "Team 1", "moves": [{"action": "drop", "source": "To Waivers",
                                          "player_id": "1", "player_name": "P1", "nfl_team": "",
                                          "position": "WR"}]},
        ]
        self.moves = tx.score_transactions(txns, self.roster, self.weeks, self.levels,
                                           self.names, 2026)

    def find(self, typ):
        return [m for m in self.moves if m["type"] == typ]

    def test_pickup_counts_started_weeks_only(self):
        (add,) = self.find("add")
        self.assertEqual((add["week"], add["first_week"], add["last_week"]), (2, 2, 3))
        self.assertEqual((add["weeks_started"], add["started_points"], add["bench_points"]),
                         (1, 20.0, 5.0))
        self.assertEqual(add["value"], 10.0)  # 20 - 10 replacement

    def test_drop_charged_what_the_rival_got(self):
        (drop,) = self.find("drop")
        self.assertEqual(drop["week"], 4)
        self.assertEqual(drop["other_team"], "Team 2")
        self.assertEqual(drop["weeks_started"], 1)  # week 5 game not final yet
        self.assertEqual(drop["value_for_team"], -20.0)

    def test_trade_is_zero_sum(self):
        (got,) = self.find("trade_in")
        (sent,) = self.find("trade_out")
        self.assertEqual((got["team"], got["other_team"]), ("Team 1", "Team 2"))
        self.assertEqual(got["value_for_team"], 9.0)  # one 18-pt start at RB (9 replacement)
        self.assertEqual(sent["value_for_team"], -9.0)
        self.assertEqual(sent["team"], "Team 2")

    def test_team_rollup(self):
        teams = {t["team"]: t for t in tx.summarize_teams(self.moves, self.names)}
        t1 = teams["Team 1"]
        self.assertEqual((t1["pickup_value"], t1["drop_cost"], t1["trade_value"]),
                         (10.0, -20.0, 9.0))
        self.assertEqual(t1["total_value"], -1.0)
        self.assertEqual(teams["Team 2"]["total_value"], -9.0)
        self.assertEqual([t["rank"] for t in tx.summarize_teams(self.moves, self.names)], [1, 2])

    def test_dud_drop_is_not_a_credit(self):
        # Rival started him for below replacement: the dropper isn't credited.
        self.roster[("1", 4)]["points"] = 2.0
        moves = tx.score_transactions(
            [{"txn_id": 1, "kind": "add/drop", "when": "Sep 30, 4:00 am", "team_id": "1",
              "team": "Team 1", "moves": [{"action": "drop", "source": "To Waivers",
                                           "player_id": "1", "player_name": "P1",
                                           "nfl_team": "", "position": "WR"}]}],
            self.roster, self.weeks, self.levels, self.names, 2026)
        self.assertEqual(moves[0]["value"], -8.0)
        self.assertEqual(moves[0]["value_for_team"], 0.0)


class RealNumbersTest(unittest.TestCase):
    def test_drake_maye_pickup(self):
        # Henry's Chuba & Skatty's Fatty claimed Drake Maye on Oct 7, 2026 (week 5).
        # His real weekly lines for them; QB replacement level was 16.68.
        weekly = [(5, 39.46, "QB"), (6, 23.8, "QB"), (7, 27.44, "QB"), (8, 22.46, "QB"),
                  (9, 18.26, "QB"), (10, 3.02, "QB"), (11, None, "BN"), (12, 0, "BN"),
                  (13, 0, "BN")]
        rows = [row(w, 9, 40881, p, slot=s, pos="QB",
                    status="Bye" if p is None else "Final") for w, p, s in weekly]
        weeks, roster, names = tx.load_rosters(rows)
        _, rs = tx.stint(roster, "40881", "9", 5, weeks)
        s = tx.score_stint(rs, {"QB": 16.68}, "QB")
        self.assertEqual((s["weeks_on_team"], s["weeks_started"]), (9, 6))
        self.assertEqual(s["started_points"], 134.44)
        self.assertEqual(s["value"], 34.36)


if __name__ == "__main__":
    unittest.main()
