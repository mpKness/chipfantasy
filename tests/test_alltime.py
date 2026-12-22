"""All-time stats tests, on two made-up four-team seasons."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import alltime  # noqa: E402
import insights  # noqa: E402

EMPTY = {k: [] for k in alltime.INPUTS}


def game(week, t1, p1, t2, p2, names=None, status="final", playoffs=0, ids=None):
    names, ids = names or {}, ids or {}
    return {"week": str(week), "matchup_index": "1", "team1": t1, "team1_points": str(p1),
            "team2": t2, "team2_points": str(p2), "status": status, "is_playoffs": str(playoffs),
            "team1_key": f"1.l.1.t.{ids[t1]}" if t1 in ids else "", "team2_key": f"1.l.1.t.{ids[t2]}" if t2 in ids else "",
            "team1_manager": names.get(t1, ""), "team2_manager": names.get(t2, "")}


N25 = {"Aces": "Ann", "Bears": "Bob", "Cats": "Cat", "Dogs": "Dan"}
N26 = {"New Aces": "ann", "Bears": "Bob", "Cats": "Cat", "Dogs": "Dan"}


def result(team, seed, w, l, pts, made, res):
    return {"team_name": team, "seed": str(seed), "wins": str(w), "losses": str(l), "ties": "0",
            "points": str(pts), "made_playoffs": str(made), "playoff_result": res}


def bracket(week, rnd, kind, t1, t2, winner):
    return {"week": str(week), "round": rnd, "bracket": kind, "team1": t1, "team2": t2, "winner": winner}


def season_2025(names=N25):
    return {**EMPTY,
            "matchups": [game(1, "Aces", 100, "Bears", 98, names), game(1, "Cats", 90, "Dogs", 60, names),
                         game(2, "Aces", 120, "Cats", 80, names), game(2, "Bears", 110, "Dogs", 70, names),
                         game(15, "Aces", 105, "Bears", 130, names, playoffs=1),
                         game(15, "Cats", 200, "Dogs", 10, names, playoffs=1)],
            "bracket": [bracket(15, "Championship", "playoffs", "Aces", "Bears", "Bears"),
                        bracket(15, "Consolation", "consolation", "Cats", "Dogs", "Cats")],
            "whatif": [result("Aces", 1, 2, 0, 220, 1, "Runner-up"), result("Bears", 2, 1, 1, 208, 1, "Champion"),
                       result("Cats", 3, 1, 1, 170, 0, "Missed playoffs"),
                       result("Dogs", 4, 0, 2, 130, 0, "Missed playoffs")],
            "luck": [{"team_name": "Aces", "luck": "0.5", "expected_wins": "1.5", "wins_left_on_bench": "0",
                      "bench_points_lost": "10", "points": "220", "optimal_points": "230", "worst_manager_rank": "4"},
                     {"team_name": "Dogs", "luck": "-0.5", "expected_wins": "0.5", "wins_left_on_bench": "2",
                      "bench_points_lost": "90", "points": "130", "optimal_points": "220", "worst_manager_rank": "1"}]}


def season_2026(names=N26):
    return {**EMPTY,
            "matchups": [game(1, "New Aces", 100, "Bears", 90, names), game(1, "Cats", 101, "Dogs", 100, names),
                         game(2, "New Aces", 0, "Cats", 0, names, status="not_started")]}


def build(names25=N25, names26=N26, overrides=None):
    return alltime.build({"2025": season_2025(names25), "2026": season_2026(names26)}, overrides)


def by_manager(rows):
    return {r["manager"]: r for r in rows}


class ManagerMatchTests(unittest.TestCase):
    def test_follows_the_manager_through_a_rename(self):
        t = build()
        ann = by_manager(t["managers"])["ann"]  # the newest season's spelling
        self.assertEqual((ann["seasons"], ann["years"], ann["team_name"]), (2, "2025, 2026", "New Aces"))
        self.assertEqual(len(t["managers"]), 4)

    def test_no_names_falls_back_to_the_team_name(self):
        rows = build(names25={})["seasons"]
        r25 = {r["team_name"]: r for r in rows if r["year"] == "2025"}
        self.assertEqual((r25["Bears"]["manager"], r25["Bears"]["matched_by"]), ("Bob", "team name"))
        # Renamed since, so there's nothing to go by: on its own until someone says who it is.
        self.assertEqual((r25["Aces"]["manager"], r25["Aces"]["matched_by"]), ("Aces", "none"))
        self.assertTrue(r25["Aces"]["check"])

    def test_corrections_win_by_id_or_team_name(self):
        rows = build(names25={}, overrides={"2025": {"Aces": "Ann"}})["seasons"]
        self.assertEqual({r["matched_by"] for r in rows if r["team_name"] == "Aces"}, {"you"})
        self.assertEqual(sum(r["manager"].lower() == "ann" for r in rows), 2)
        data = season_2025({})
        data["matchups"] = [game(1, "Aces", 1, "Bears", 2, ids={"Aces": 7})]
        e = alltime.match_managers({"2025": data}, {"2025": {"7": "Zed"}})
        self.assertEqual({x["team_name"]: x["manager"] for x in e}["Aces"], "Zed")

    def test_shared_nickname_is_split_by_team(self):
        rows = build(names25={**N25, "Dogs": "Bob"})["seasons"]
        names = {(r["year"], r["team_name"]): r["manager"] for r in rows}
        self.assertEqual(names[("2025", "Bears")], "Bob (Bears)")
        self.assertEqual(names[("2025", "Dogs")], "Bob (Dogs)")
        self.assertEqual(names[("2026", "Bears")], "Bob (Bears)")

    def test_hidden_nickname_is_no_name(self):
        rows = build(names26={**N26, "Dogs": "--hidden--"})["seasons"]
        dogs = next(r for r in rows if r["year"] == "2026" and r["team_name"] == "Dogs")
        self.assertEqual((dogs["manager"], dogs["matched_by"]), ("Dan", "team name"))


class TableTests(unittest.TestCase):
    def setUp(self):
        self.t = build()
        self.m = by_manager(self.t["managers"])

    def test_trophies_and_career_record(self):
        bob, ann, dan = self.m["Bob"], self.m["ann"], self.m["Dan"]
        self.assertEqual((bob["titles"], bob["title_years"], bob["trophy_rank"]), (1, "2025", 1))
        self.assertEqual((ann["runner_ups"], ann["playoff_trips"], ann["rank"]), (1, 1, 1))
        # Regular season only; the playoff game is counted apart.
        self.assertEqual((ann["wins"], ann["losses"], ann["win_pct"]), (3, 0, 1.0))
        self.assertEqual((ann["playoff_wins"], ann["playoff_losses"]), (0, 1))
        # 2026 hasn't reached the playoffs, so nobody is last yet.
        self.assertEqual((dan["last_places"], dan["last_place_years"]), (1, "2025"))

    def test_unplayed_and_consolation_games_dont_count(self):
        cat = self.m["Cat"]
        self.assertEqual((cat["wins"], cat["losses"], cat["ties"]), (2, 1, 0))
        high = [r for r in self.t["records"] if r["category"] == "Highest score"]
        self.assertEqual((high[0]["value"], high[0]["manager"], high[0]["detail"]), (130.0, "Bob", "130-105, Championship"))

    def test_head_to_head_includes_playoffs(self):
        h = {(r["manager"], r["opponent"]): r for r in self.t["h2h"]}
        r = h[("ann", "Bob")]
        self.assertEqual((r["wins"], r["losses"], r["playoff_losses"]), (2, 1, 1))
        self.assertEqual(r["last_meeting"], "2026 wk 1: W 100-90")
        self.assertEqual((self.m["Dan"]["nemesis"], self.m["Dan"]["nemesis_record"]), ("Cat", "0-2"))
        self.assertEqual(self.m["Cat"]["favorite_victim"], "Dan")

    def test_streaks_cross_seasons(self):
        r = next(r for r in self.t["records"] if r["category"] == "Longest losing streak")
        self.assertEqual((r["manager"], r["value"], r["detail"]), ("Dan", 3, "2025 wk 1 to now"))

    def test_streak_breaks_over_a_missed_season(self):
        t = alltime.build({"2023": season_2025(), "2026": season_2026()})
        r = next(r for r in t["records"] if r["category"] == "Longest losing streak")
        self.assertEqual(r["value"], 2)

    def test_season_records_need_a_finished_regular_season(self):
        self.assertEqual({r["year"] for r in self.t["records"] if r["category"] == "Best regular season"}, {"2025"})

    def test_heartbreak_and_worst_manager(self):
        self.assertEqual(self.m["Bob"]["heartbreak_losses"], 1)   # 98-100
        self.assertEqual(self.m["Dan"]["heartbreak_losses"], 1)   # 100-101
        self.assertEqual(self.m["Dan"]["heartbreak_rank"], 1)     # more points in a loss
        self.assertEqual((self.m["Dan"]["worst_manager_rank"], self.m["Dan"]["worst_manager_awards"]), (1, 1))
        self.assertIsNone(self.m["Bob"]["wins_left_on_bench"])    # no luck CSV row: unknown, not 0

    def test_results_worked_out_without_playoff_files(self):
        data = season_2025()
        data["bracket"] = data["whatif"] = []
        rows = alltime.build({"2025": data})["seasons"]
        self.assertEqual({r["team_name"]: r["seed"] for r in rows}["Aces"], 1)


class PlayerAndMoveTests(unittest.TestCase):
    def test_players_follow_manager_across_seasons(self):
        def p(team, week, pts, starter=1, name="Star", key="1.p.9"):
            return {"week": str(week), "team_name": team, "player_name": name, "player_key": key,
                    "primary_pos": "RB", "roster_slot": "RB" if starter else "BN",
                    "was_starter": str(starter), "points": str(pts)}
        a, b = season_2025(), season_2026()
        a["players"] = [p("Aces", 1, 20), p("Aces", 2, 30, starter=0), p("Aces", 15, 10),
                        p("Cats", 15, 50, name="Late", key="1.p.8")]
        b["players"] = [p("New Aces", 1, 5, key="2.p.9")]
        rows = alltime.build({"2025": a, "2026": b})["players"]
        star = next(r for r in rows if r["manager"] == "ann")
        self.assertEqual((star["points"], star["starts"], star["seasons"], star["best_season"]),
                         (35.0, 3, 2, "2025: 30.0"))
        # A consolation game adds no points.
        self.assertEqual(next(r for r in rows if r["player_name"] == "Late")["points"], 0)

    def test_moves(self):
        a = season_2025()
        pick = {"overall_pick": "5", "round": "2", "season_points": "250", "fantasy_team": "Aces"}
        a["draft_picks"] = [{**pick, "player_name": "Gem", "surplus": "80", "is_keeper": "0"},
                            {**pick, "player_name": "Kept", "surplus": "99", "is_keeper": "1"},
                            {**pick, "player_name": "Dud", "surplus": "-40", "is_keeper": "0"}]
        a["transactions"] = [{"type": "add", "team": "Dogs", "player_name": "Wire", "week": "3",
                              "weeks_started": "4", "started_points": "60", "value_for_team": "22"},
                             {"type": "drop", "team": "Dogs", "player_name": "Gone", "value_for_team": "-9"}]
        a["trades"] = [{"team_a": "Bears", "team_a_got": "X", "team_b": "Cats", "team_b_got": "Y",
                        "winner": "Bears", "margin": "12"}]
        rows = {r["kind"]: r for r in alltime.build({"2025": a})["moves"]}
        self.assertEqual((rows["Draft steal"]["manager"], rows["Draft steal"]["value"]), ("Ann", 80.0))
        self.assertIn("Dud", rows["Draft bust"]["description"])
        self.assertEqual(rows["Pickup"]["manager"], "Dan")
        self.assertEqual(rows["Trade"]["description"], "Got X from Cat for Y")


class CliTests(unittest.TestCase):
    def test_reads_folders_and_writes_every_csv(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        for year, data in (("2025", season_2025({})), ("2026", season_2026())):
            os.makedirs(os.path.join(tmp, "seasons", year))
            for name, rows in data.items():
                if rows:
                    insights.write_csv(rows, list(rows[0]), os.path.join(tmp, "seasons", year, f"{name}.csv"))
        with open(os.path.join(tmp, "managers.json"), "w", encoding="utf-8") as f:
            json.dump({"2025": {"Aces": "Ann"}}, f)
        alltime.main(["--seasons-dir", os.path.join(tmp, "seasons")])
        for name in alltime.OUTPUTS:
            self.assertTrue(os.path.exists(os.path.join(tmp, "alltime", f"{name}.csv")), name)
        rows = insights.read_csv(os.path.join(tmp, "alltime", "managers.csv"))
        self.assertEqual(len(rows), 4)
        alltime.main(["--seasons-dir", os.path.join(tmp, "seasons"), "--years", "2026"])
        rows = insights.read_csv(os.path.join(tmp, "alltime", "managers.csv"))
        self.assertEqual({r["years"] for r in rows}, {"2026"})


if __name__ == "__main__":
    unittest.main()
