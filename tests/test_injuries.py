"""Tests for the injury summary and the status/game fields read from matchup pages."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import injuries  # noqa: E402
import yahoo_web as yw  # noqa: E402

# Player cells copied from a real 2026 week 8 matchup page (trimmed).
OUT_CELL = """<td><div class="ysf-player-name"><a class="Nowrap name F-link playernote"
 data-ys-playerid="31883" title="A.J. Brown">A.J. Brown</a><span class="ysf-player-status Nowrap
 F-injury Fz-xxs"><span class="Pstart-sm" title="IR" alt="IR">IR</span></span>
 <span class="D-b"><span class="Fz-xxs">NE - WR</span> </span></div>
 <div class="ysf-player-detail Nowrap Fz-xxs Lh-xs"><span class="ysf-game-status  Fw-b"><a
 class="F-reset D-if Ai-c">Final W 24-19            @&nbsp;</a><a class="Inline F-rank-bad">Mia</a>
 </span></div></td>"""
BYE_CELL = """<td><div class="ysf-player-name"><a class="Nowrap name F-link playernote"
 data-ys-playerid="41902" title="Woody Marks">Woody Marks</a>
 <span class="D-b"><span class="Fz-xxs">Hou - RB</span> </span></div>
 <div class="ysf-player-detail Nowrap Fz-xxs Lh-xs"><span class="ysf-game-status  game-status-bye">
 Bye</span></div></td>"""


class PlayerCellTests(unittest.TestCase):
    def cell(self, html):
        return yw._parse_player_cell(yw._soup(html).td)

    def test_injury_tag_and_game(self):
        p = self.cell(OUT_CELL)
        self.assertEqual((p["nfl_team"], p["primary_pos"]), ("NE", "WR"))
        self.assertEqual(p["status_now"], "IR")
        self.assertEqual(p["game_status"], "Final W 24-19 @ Mia")

    def test_bye_and_no_tag(self):
        p = self.cell(BYE_CELL)
        self.assertEqual((p["status_now"], p["game_status"]), ("", "Bye"))


def row(week, team, name, nfl, slot, pts, proj, game="Final", status=""):
    return {"week": week, "team_name": team, "player_key": name, "player_name": name,
            "nfl_team": nfl, "roster_slot": slot,
            "was_starter": 0 if slot in ("BN", "IR") else 1,
            "points": pts, "projected_points": proj, "game_status": game, "status_now": status}


class SummaryTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            # Team A: star RB plays 2 weeks (20, 10), then out 2 weeks, one of them still started.
            row(1, "A", "Star", "Bal", "RB", 20.0, 18.0),
            row(2, "A", "Star", "Bal", "RB", 10.0, 17.0),
            row(3, "A", "Star", "Bal", "RB", 0.0, 0.0, status="IR"),
            row(4, "A", "Star", "Bal", "IR", 0.0, 0.0, status="IR"),
            # Bye week: not a miss even though 0 / 0.
            row(5, "A", "Star", "Bal", "BN", None, 0.0, game="Bye", status="IR"),
            # Team A bench guy who played and scored 0 with a projection: not a miss.
            row(3, "A", "Dud", "Mia", "BN", 0.0, 6.0),
            # Team B: backup (never started) misses a week.
            row(1, "B", "Backup", "Den", "BN", 4.0, 5.0),
            row(2, "B", "Backup", "Den", "BN", 0.0, 0.0),
            row(1, "B", "Starter", "Den", "WR", 12.0, 11.0),
            row(2, "B", "Starter", "Den", "WR", 9.0, 11.0),
        ]
        self.teams = {t["team_name"]: t for t in injuries.summarize(self.rows)}

    def test_missed_flags(self):
        flags = [(r["week"], r["player_name"], r["missed_game"]) for r in self.rows]
        self.assertIn((3, "Star", 1), flags)
        self.assertIn((4, "Star", 1), flags)
        self.assertIn((5, "Star", 0), flags)
        self.assertIn((3, "Dud", 0), flags)
        self.assertIn((2, "Backup", 1), flags)

    def test_team_a(self):
        a = self.teams["A"]
        self.assertEqual(a["rank"], 1)
        self.assertEqual(a["regulars_weeks_missed"], 2)
        self.assertEqual(a["regulars_points_lost"], 30.0)  # 2 weeks x 15.0 average
        self.assertEqual(a["dead_lineup_spots"], 1)
        self.assertEqual(a["ir_slot_weeks"], 1)
        self.assertEqual(a["injured_now"], "Star")
        self.assertEqual(a["biggest_losses"], "Star (2 wks, 30.0 pts)")

    def test_bench_loss_counts_only_in_all(self):
        b = self.teams["B"]
        self.assertEqual((b["regulars_points_lost"], b["all_points_lost"]), (0.0, 4.0))

    def test_weeks_before_debut_dont_count_unless_on_ir(self):
        rows = [row(1, "A", "Rookie", "Cle", "BN", 0.0, 0.0),
                row(2, "A", "Rookie", "Cle", "QB", 22.0, 13.0),
                row(3, "A", "Rookie", "Cle", "BN", 0.0, 0.0),
                row(1, "B", "Hurt", "Cle", "IR", 0.0, 0.0)]
        injuries.mark_missed_games(rows)
        self.assertEqual([r["missed_game"] for r in rows], [0, 0, 1, 1])

    def test_bye_inferred_without_game_status(self):
        rows = [row(2, "A", "X", "Hou", "WR", 0.0, 0.0, game=""),
                row(2, "B", "Y", "Hou", "BN", 0.0, 0.0, game=""),
                row(2, "A", "Z", "Bal", "WR", 0.0, 0.0, game=""),
                row(2, "B", "W", "Bal", "QB", 15.0, 14.0, game=""),
                row(1, "A", "Z", "Bal", "WR", 9.0, 8.0, game="")]
        injuries.mark_missed_games(rows)
        self.assertEqual([r["missed_game"] for r in rows], [0, 0, 1, 0, 0])


class GamesLostTests(unittest.TestCase):
    def test_net_loss_flips_a_close_loss_only(self):
        def r(week, team, opp, pts):
            return {"week": week, "team_name": team, "opponent_name": opp, "was_starter": 1, "points": pts}
        rows = [r(1, "A", "B", 90), r(1, "B", "A", 95), r(2, "A", "B", 60), r(2, "B", "A", 100)]
        out = injuries.games_lost_to_injury(rows, {("A", 1): 8.0, ("A", 2): 8.0})
        self.assertEqual(out["A"], ["Wk 1 vs B (L 90.0-95.0, 8.0 net lost)"])

    def test_summary_has_new_columns_at_the_end(self):
        self.assertEqual(injuries.INJURY_FIELDS[-3:],
                         ["regulars_net_points_lost", "wins_lost_to_injury", "games_lost_to_injury"])


class NflStatusTests(unittest.TestCase):
    """Uses the NFL's weekly roster status / injury report instead of the estimate."""

    def setUp(self):
        roster = [
            # gsis, yahoo_id, name, pos, team, week, status, abbr
            ("G1", "31002", "Lamar Jackson", "QB", "BAL", 3, "RES", "R01"),
            ("G2", "", "Jeremiyah Love", "RB", "LA", 3, "INA", "A01"),
            ("G3", "41930", "Shedeur Sanders", "QB", "CLE", 3, "ACT", "A01"),
            ("G4", "31856", "Josh Jacobs", "RB", "GB", 3, "ACT", "A01"),
            ("G4", "31856", "Josh Jacobs", "RB", "GB", 3, "EXE", "E02"),
        ]
        roster_rows = [dict(zip(("gsis_id", "yahoo_id", "full_name", "position", "team",
                                 "week", "status", "status_description_abbr"), r))
                       for r in roster]
        injury_rows = [{"gsis_id": "G2", "week": "3", "report_status": "Out",
                        "report_primary_injury": "Ankle"}]
        from nfl_status import NflStatus
        self.nfl = NflStatus(roster_rows, injury_rows)

    def test_fill_blank_position_and_team(self):
        # Older seasons' matchup pages leave bench players without a position, and a player on
        # a bye without a team: both come from the NFL rosters, in the pages' own team style.
        rows = [{"week": 3, "player_key": "461.p.31856", "primary_pos": "", "nfl_team": ""},
                {"week": 3, "player_key": "461.p.41930", "primary_pos": "QB", "nfl_team": "Cle"},
                {"week": 3, "player_key": "461.p.99999", "primary_pos": "", "nfl_team": "Chi"},
                {"week": 3, "player_key": "461.p.31002", "primary_pos": "", "nfl_team": "Bal"}]
        self.assertEqual(injuries.fill_player_details(rows, self.nfl), 2)
        self.assertEqual((rows[0]["primary_pos"], rows[0]["nfl_team"]), ("RB", "GB"))
        self.assertEqual(rows[2]["primary_pos"], "")  # not in the NFL data: left blank
        self.assertEqual((rows[3]["primary_pos"], rows[3]["nfl_team"]), ("QB", "Bal"))
        self.assertEqual(injuries.fill_player_details(rows, None), 0)

    def test_reasons(self):
        a = self.nfl.absence
        self.assertEqual(a("470.p.31002", "Lamar Jackson", "QB", "Bal", 3), (True, "reserve list: IR"))
        # No yahoo_id in the data: matched by name, "Jr."/punctuation ignored, LA == LAR.
        self.assertEqual(a("470.p.1", "Jeremiyah Love", "RB", "LAR", 3),
                         (True, "injury report: Out (Ankle)"))
        self.assertEqual(a("470.p.41930", "Shedeur Sanders", "QB", "Cle", 3),
                         (False, "not on injury report"))
        self.assertEqual(a("470.p.31856", "Josh Jacobs", "RB", "GB", 3), (False, "exempt/suspended"))
        self.assertEqual(a("470.p.31002", "Lamar Jackson", "QB", "Bal", 4), (None, ""))  # no data

    def test_injury_status_for_any_week(self):
        s = self.nfl.injury_status
        self.assertEqual(s("470.p.31002", "Lamar Jackson", "QB", "Bal", 3), (True, "IR"))
        self.assertEqual(s("470.p.1", "Jeremiyah Love", "RB", "LAR", 3), (True, "Out (Ankle)"))
        self.assertEqual(s("470.p.41930", "Shedeur Sanders", "QB", "Cle", 3), (False, ""))
        self.assertEqual(s("470.p.41930", "Shedeur Sanders", "QB", "Cle", 9), (None, ""))

    def test_was_injured_even_when_he_played(self):
        r = row(3, "A", "470.p.1", "LAR", "RB", 14.0, 12.0)
        r.update(player_name="Jeremiyah Love", primary_pos="RB")
        injuries.mark_missed_games([r], self.nfl)
        self.assertEqual((r["was_injured"], r["injury_status"], r["missed_game"]),
                         (1, "Out (Ankle)", 0))

    def test_backup_who_sat_is_not_an_injury(self):
        rows = [row(2, "A", "470.p.41930", "Cle", "QB", 22.0, 13.0),
                row(3, "A", "470.p.41930", "Cle", "BN", 0.0, 0.0)]
        for r in rows:
            r["player_name"] = "Shedeur Sanders"
            r["primary_pos"] = "QB"
        injuries.mark_missed_games(rows, self.nfl)
        self.assertEqual((rows[1]["missed_game"], rows[1]["absence_reason"]),
                         (0, "not on injury report"))


if __name__ == "__main__":
    unittest.main()
