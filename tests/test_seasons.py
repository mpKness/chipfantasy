"""Seasons: each season's CSVs in app_data/seasons/<year>/, the season picker, publishing them all."""

import json
import os
import shutil
import tempfile
import unittest
from datetime import date
from unittest import mock

from fastapi import HTTPException

import yahoo_web
from server import api, config, datasets, publish, refresh


class BaseUrlTests(unittest.TestCase):
    today = date(2026, 12, 20)

    def test_current_season_has_no_year(self):
        self.assertEqual(yahoo_web.base_url(None, self.today), yahoo_web.BASE)
        self.assertEqual(yahoo_web.base_url(2026, self.today), yahoo_web.BASE)

    def test_past_season_has_year(self):
        self.assertEqual(yahoo_web.base_url(2024, self.today),
                         "https://football.fantasysports.yahoo.com/2024/f1")

    def test_season_rolls_over_in_august(self):
        self.assertEqual(yahoo_web.default_year(date(2027, 7, 31)), 2026)
        self.assertEqual(yahoo_web.default_year(date(2027, 8, 1)), 2027)


class SeasonDataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.data = os.path.join(self.tmp, "app_data")
        os.makedirs(self.data)
        self.patches = [mock.patch.object(config, "DATA_DIR", self.data),
                        mock.patch.object(config, "SETTINGS_FILE", os.path.join(self.data, "settings.json"))]
        for p in self.patches:
            p.start()
        config.save_settings({"league_id": "199661", "season": "2026",
                              "past_seasons": {"2024": {"league_id": "111", "playoff_start_week": 14}}})

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp)

    def write(self, rel, text):
        path = os.path.join(self.data, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def test_seasons_newest_first(self):
        s = config.seasons()
        self.assertEqual(list(s), ["2026", "2024"])
        self.assertEqual(s["2026"], {"league_id": "199661", "playoff_start_week": 15, "current": True})
        self.assertEqual(s["2024"], {"league_id": "111", "playoff_start_week": 14, "current": False})

    def test_paths_per_season(self):
        self.assertEqual(config.data_path("players.csv"),
                         os.path.join(self.data, "seasons", "2026", "players.csv"))
        self.assertEqual(config.data_path("players.csv", "2024"),
                         os.path.join(self.data, "seasons", "2024", "players.csv"))

    def test_old_files_move_into_current_season(self):
        self.write("matchups.csv", "week\n1\n")
        self.write(os.path.join("seasons", "2026", "players.csv"), "new\n")
        self.write("players.csv", "old\n")
        self.assertEqual(datasets.migrate(), ["matchups.csv"])
        self.assertTrue(os.path.exists(config.data_path("matchups.csv", "2026")))
        # Never overwrites what's already in the season folder.
        with open(config.data_path("players.csv", "2026"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "new\n")

    def test_refresh_past_season(self):
        cmd = refresh.step_command("season", config.load_settings(), "2024")
        self.assertEqual(cmd[cmd.index("--league-id") + 1], "111")
        self.assertEqual(cmd[cmd.index("--year") + 1], "2024")
        self.assertEqual(cmd[cmd.index("--playoff-start-week") + 1], "14")
        self.assertEqual(cmd[cmd.index("--players-out") + 1], config.data_path("players.csv", "2024"))
        checks = refresh.step_command("checks", config.load_settings(), "2024")
        self.assertEqual(checks[checks.index("--matchups-csv") + 1], config.data_path("matchups.csv", "2024"))

    def test_refresh_unknown_season(self):
        with self.assertRaises(ValueError):
            refresh.step_command("season", config.load_settings(), "2019")
        with self.assertRaises(ValueError):
            refresh.RefreshJob().start(["season"], "2019")

    def test_refresh_several_seasons(self):
        import sys

        def fake(step, settings, season):
            # 2024's season pull fails; everything else succeeds and writes nothing.
            code = 1 if (step, season) == ("season", "2024") else 0
            return [sys.executable, "-c", f"print('{step} {season}'); raise SystemExit({code})"]

        job = refresh.RefreshJob()
        with mock.patch.object(refresh, "step_command", fake):
            job.start(["season", "draft"], seasons=["2026", "2024"])
            for _ in range(200):
                if job.snapshot()["state"] != "running":
                    break
                import time
                time.sleep(0.05)
        snap = job.snapshot()
        self.assertEqual(snap["season"], "2024, 2026")
        self.assertEqual(snap["state"], "warning")
        states = [(s["season"], s["id"], s["state"]) for s in snap["steps"]]
        self.assertEqual(states[:2], [("2024", "season", "failed"), ("2024", "draft", "skipped")])
        self.assertIn(("2026", "draft", "done"), states)
        self.assertTrue(snap["steps"][0]["label"].startswith("2024: "))
        # All time comes once, at the very end (skipped here: no season wrote any matchups).
        self.assertEqual(states[-1], ("all", "alltime", "skipped"))
        self.assertEqual(sum(s[1] == "alltime" for s in states), 1)

    def test_api_reads_picked_season(self):
        self.write(os.path.join("seasons", "2024", "draft_grades.csv"), "rank,team\n1,Old Champs\n")
        self.assertEqual(api.data("draft_grades", "2024"), [{"rank": 1, "team": "Old Champs"}])
        with self.assertRaises(HTTPException):
            api.data("draft_grades", "2026")  # nothing pulled for 2026 yet
        with self.assertRaises(HTTPException):
            api.data("draft_grades", "../..")  # only seasons in Settings
        st = api.status("2024")
        self.assertEqual(st["season"], "2026")
        self.assertEqual([(x["year"], x["has_data"]) for x in st["seasons"]], [("2026", False), ("2024", True)])
        self.assertTrue(st["datasets"]["draft_grades"]["exists"])

    def test_new_year_keeps_old_season(self):
        api.update_settings(api.SettingsRequest(league_id="222", season="2027"))
        s = config.seasons()
        self.assertEqual(list(s), ["2027", "2026", "2024"])
        self.assertEqual(s["2026"]["league_id"], "199661")
        self.assertEqual(s["2027"]["league_id"], "222")

    def test_add_and_remove_past_season(self):
        api.save_season(api.SeasonRequest(year="2025", league_id="333"))
        self.assertEqual(config.seasons()["2025"]["league_id"], "333")
        with self.assertRaises(HTTPException):
            api.save_season(api.SeasonRequest(year="2026", league_id="1"))  # that's the current one
        with self.assertRaises(HTTPException):
            api.save_season(api.SeasonRequest(year="1999", league_id="1"))
        api.remove_season("2025")
        self.assertNotIn("2025", config.seasons())

    def test_publish_every_season(self):
        viewer = os.path.join(self.tmp, "viewer")
        os.makedirs(viewer)
        with open(os.path.join(viewer, "index.html"), "w") as f:
            f.write("<html></html>")
        self.write(os.path.join("seasons", "2026", "draft_grades.csv"), "rank,team\n1,Trash Cans\n")
        self.write(os.path.join("seasons", "2024", "draft_grades.csv"), "rank,team\n1,Old Champs\n")
        dest = os.path.join(self.tmp, "out")
        self.assertEqual(publish.stage(dest, viewer), ["draft_grades"])
        out = os.path.join(dest, "data")
        for rel in ("draft_grades.json", "draft_grades.csv", "2026/draft_grades.json", "2024/draft_grades.csv"):
            self.assertTrue(os.path.exists(os.path.join(out, rel)), rel)
        with open(os.path.join(out, "2024", "draft_grades.json")) as f:
            self.assertEqual(json.load(f)[0]["team"], "Old Champs")
        with open(os.path.join(out, "status.json")) as f:
            status = json.load(f)
        self.assertEqual(status["season"], "2026")
        self.assertEqual([s["year"] for s in status["seasons"]], ["2026", "2024"])
        self.assertEqual(status["seasons"][1]["league_id"], "111")
        self.assertEqual(list(status["datasets"]), ["draft_grades"])

    def write_games(self, year, manager):
        self.write(os.path.join("seasons", year, "matchups.csv"),
                   "week,matchup_index,team1,team1_points,team2,team2_points,winner,status,is_playoffs,"
                   "team1_key,team2_key,team1_manager,team2_manager\n"
                   f"1,1,Cans,100,Dogs,90,Cans,final,0,1.l.1.t.1,1.l.1.t.2,{manager},Dee\n")

    def test_all_time_and_name_corrections(self):
        self.write_games("2024", "Al")
        self.write_games("2026", "Alan")
        self.write_games("2019", "Old")  # not in Settings, so it doesn't count
        self.assertFalse(api.status()["alltime"])
        self.assertTrue(refresh.alltime_stale())
        self.assertEqual(api.update_alltime(only_if_stale=True), "")
        self.assertFalse(refresh.alltime_stale())
        self.assertTrue(api.status("all")["alltime"])
        self.assertEqual({r["manager"] for r in api.data("managers", "all")}, {"Al", "Alan", "Dee"})
        # Same person, two nicknames: correct the older one and the seasons join up.
        api.set_manager(api.ManagerRequest(year="2024", team="1", manager=" Alan "))
        alan = next(r for r in api.data("managers", "all") if r["manager"] == "Alan")
        self.assertEqual((alan["seasons"], alan["wins"], alan["years"]), (2, 2, "2024, 2026"))
        self.assertEqual(config.load_names(), {"2024": {"1": "Alan"}})
        with self.assertRaises(HTTPException):  # Dee has the other team
            api.set_manager(api.ManagerRequest(year="2024", team="1", manager="dee"))
        with self.assertRaises(HTTPException):
            api.set_manager(api.ManagerRequest(year="2024", team="9", manager="X"))
        api.set_manager(api.ManagerRequest(year="2024", team="1"))
        self.assertEqual(config.load_names(), {})
        with self.assertRaises(HTTPException):
            api.data("matchups", "all")  # season datasets aren't all-time ones
        api.remove_season("2024")
        self.assertEqual({r["years"] for r in api.data("managers", "all")}, {"2026"})

    def test_publish_all_time(self):
        self.write_games("2026", "Al")
        api.update_alltime()
        viewer = os.path.join(self.tmp, "viewer")
        os.makedirs(viewer)
        with open(os.path.join(viewer, "index.html"), "w") as f:
            f.write("<html></html>")
        config.save_name("2026", "1", "Cans", "Al")
        dest = os.path.join(self.tmp, "out")
        publish.stage(dest, viewer)
        for name in datasets.ALLTIME_DATASETS:
            self.assertTrue(os.path.exists(os.path.join(dest, "data", "all", f"{name}.json")), name)
        with open(os.path.join(dest, "data", "status.json")) as f:
            self.assertEqual(json.load(f)["alltime"]["datasets"]["managers"]["file"], "managers.csv")
        self.assertFalse(os.path.exists(os.path.join(dest, "data", "managers.json")))

    def test_publish_past_season_only(self):
        viewer = os.path.join(self.tmp, "viewer")
        os.makedirs(viewer)
        with open(os.path.join(viewer, "index.html"), "w") as f:
            f.write("<html></html>")
        self.write(os.path.join("seasons", "2024", "draft_grades.csv"), "rank,team\n1,Old Champs\n")
        dest = os.path.join(self.tmp, "out")
        publish.stage(dest, viewer)
        with open(os.path.join(dest, "data", "status.json")) as f:
            self.assertEqual(json.load(f)["season"], "2024")


if __name__ == "__main__":
    unittest.main()
