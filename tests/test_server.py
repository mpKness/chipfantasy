import unittest

from server import datasets, refresh


class DatasetValueTests(unittest.TestCase):
    def test_numbers_and_blanks(self):
        self.assertEqual(datasets._value("points", "12.5"), 12.5)
        self.assertEqual(datasets._value("week", "3"), 3)
        self.assertIsNone(datasets._value("points", ""))
        self.assertEqual(datasets._value("team_name", "Trash Cans"), "Trash Cans")

    def test_id_columns_stay_text(self):
        self.assertEqual(datasets._value("player_id", "33393"), "33393")
        self.assertEqual(datasets._value("player_key", "470.p.33389"), "470.p.33389")


class StepCommandTests(unittest.TestCase):
    settings = {"league_id": "199661", "cookie_file": "yahoo_cookie.txt"}

    def test_season_writes_into_app_data(self):
        cmd = refresh.step_command("season", self.settings)
        self.assertIn("main.py", cmd)
        self.assertEqual(cmd[cmd.index("--source") + 1], "web")
        self.assertTrue(cmd[cmd.index("--players-out") + 1].endswith("players.csv"))

    def test_transactions_reads_season_players(self):
        cmd = refresh.step_command("transactions", self.settings)
        self.assertTrue(cmd[cmd.index("--players-csv") + 1].endswith("players.csv"))

    def test_data_check_reads_app_data(self):
        cmd = refresh.step_command("checks", self.settings)
        self.assertIn("validate.py", cmd)
        self.assertTrue(cmd[cmd.index("--matchups-csv") + 1].endswith("matchups.csv"))
        self.assertTrue(cmd[cmd.index("--checks-out") + 1].endswith("data_checks.csv"))
        self.assertIn("checks", refresh.AUTO_STEPS)
        self.assertNotIn("checks", refresh.STEP_ORDER)

    def test_insights_reads_csvs_without_cookie(self):
        cmd = refresh.step_command("insights", self.settings)
        self.assertIn("insights.py", cmd)
        self.assertNotIn("--cookie-file", cmd)
        self.assertTrue(cmd[cmd.index("--lineups-out") + 1].endswith("lineups.csv"))
        self.assertNotIn("insights", refresh.STEP_ORDER)  # automatic, not a checkbox

    def test_playoffs_reads_csvs_without_cookie(self):
        cmd = refresh.step_command("playoffs", self.settings)
        self.assertIn("playoffs.py", cmd)
        self.assertNotIn("--cookie-file", cmd)
        self.assertTrue(cmd[cmd.index("--luck-csv") + 1].endswith("luck.csv"))
        self.assertTrue(cmd[cmd.index("--whatif-out") + 1].endswith("whatif.csv"))
        # After insights (needs its luck CSV), not a checkbox.
        self.assertLess(refresh.AUTO_STEPS.index("insights"), refresh.AUTO_STEPS.index("playoffs"))
        self.assertNotIn("playoffs", refresh.STEP_ORDER)

    def test_start_needs_a_step(self):
        with self.assertRaises(ValueError):
            refresh.RefreshJob().start(["nope"])


if __name__ == "__main__":
    unittest.main()
