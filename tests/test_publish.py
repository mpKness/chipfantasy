import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from server import config, publish


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.data = os.path.join(self.tmp, "app_data")
        self.viewer = os.path.join(self.tmp, "dist-viewer")
        os.makedirs(os.path.join(self.viewer, "assets"))
        os.makedirs(self.data)
        with open(os.path.join(self.viewer, "index.html"), "w") as f:
            f.write("<html></html>")
        self.patch = mock.patch.object(config, "DATA_DIR", self.data)
        self.patch.start()
        self.settings = {"league_id": "199661", "cookie_file": "yahoo_cookie.txt"}

    def tearDown(self):
        self.patch.stop()
        shutil.rmtree(self.tmp)

    def write(self, name, text):
        with open(os.path.join(self.data, name), "w", encoding="utf-8") as f:
            f.write(text)

    def test_stage_copies_site_and_data_only(self):
        self.write("draft_grades.csv", "rank,team,grade\n1,Trash Cans,A\n")
        self.write("settings.json", '{"cf_api_token": "secret"}')
        dest = os.path.join(self.tmp, "out")
        included = publish.stage(dest, self.viewer, self.settings)
        self.assertEqual(included, ["draft_grades"])
        self.assertTrue(os.path.exists(os.path.join(dest, "index.html")))
        self.assertTrue(os.path.exists(os.path.join(dest, "_headers")))
        with open(os.path.join(dest, "data", "draft_grades.json")) as f:
            self.assertEqual(json.load(f), [{"rank": 1, "team": "Trash Cans", "grade": "A"}])
        self.assertTrue(os.path.exists(os.path.join(dest, "data", "draft_grades.csv")))
        with open(os.path.join(dest, "data", "status.json")) as f:
            status = json.load(f)
        self.assertEqual(status["league_id"], "199661")
        self.assertEqual(list(status["datasets"]), ["draft_grades"])
        self.assertEqual(status["datasets"]["draft_grades"]["file"], "draft_grades.csv")
        # Nothing but the site and data/ goes up: no settings, no cookie.
        uploaded = [os.path.relpath(os.path.join(r, f), dest) for r, _, fs in os.walk(dest) for f in fs]
        self.assertFalse([p for p in uploaded if "settings" in p or "cookie" in p])

    def test_stage_needs_data(self):
        with self.assertRaises(publish.PublishError):
            publish.stage(os.path.join(self.tmp, "out"), self.viewer, self.settings)

    def test_site_url_from_wrangler_output(self):
        out = "✨ Deployment complete! Take a peek over at https://1a2b3c4d.chip-fantasy-9x.pages.dev"
        self.assertEqual(publish.site_url(out, "chip-fantasy"), "https://chip-fantasy-9x.pages.dev")
        self.assertEqual(publish.site_url("", "chip-fantasy"), "https://chip-fantasy.pages.dev")

    def test_explain_errors(self):
        self.assertIn("internet", publish.explain("[ERROR] fetch failed", "x"))
        self.assertIn("API token", publish.explain("Authentication error [code: 10000]", "x"))
        self.assertEqual(publish.explain("something else", "x"), "x")

    def test_upload_failure_details_from_log_file(self):
        log = os.path.join(self.tmp, "wrangler.log")
        with open(log, "w") as f:
            f.write("--- 2026 debug\nPOST /pages/assets/upload\nfailed: TypeError: fetch failed\n"
                    "  [cause]: Error: read ECONNRESET\nretrying...\n")
        out = f'✘ [ERROR] Failed to upload files. Please try again. Error: {{}})\nLogs were written to "{log}"'
        details = publish.failure_details(out)
        self.assertIn("failed: TypeError: fetch failed", details)
        self.assertTrue(any("ECONNRESET" in l for l in details))
        self.assertIn("network", publish.explain(out, "x"))
        self.assertEqual(publish.failure_details("no log line"), [])

    def test_stage_github_branch_layout(self):
        site = os.path.join(self.tmp, "site")
        os.makedirs(site)
        with open(os.path.join(site, "index.html"), "w") as f:
            f.write("x")
        dest = os.path.join(self.tmp, "gh")
        publish.stage_github(dest, site, "chip-fantasy")
        self.assertTrue(os.path.exists(os.path.join(dest, "public", "index.html")))
        with open(os.path.join(dest, ".github", "workflows", "deploy.yml")) as f:
            wf = f.read()
        self.assertIn("pages deploy public --project-name chip-fantasy", wf)
        self.assertIn("CLOUDFLARE_API_TOKEN: ${{ secrets.CLOUDFLARE_API_TOKEN }}", wf)
        self.assertIn("branches: [site]", wf)

    def test_github_actions_url(self):
        url = "https://github.com/mpKness/chipfantasy/actions"
        self.assertEqual(publish.github_actions_url("https://github.com/mpKness/chipfantasy.git"), url)
        self.assertEqual(publish.github_actions_url("git@github.com:mpKness/chipfantasy.git"), url)
        self.assertEqual(publish.github_actions_url("/tmp/bare.git"), "")

    def test_github_method_needs_no_local_token(self):
        self.assertEqual(publish.missing_settings({"cf_method": "github", "cf_project": "chip-fantasy"}), [])

    def test_missing_settings(self):
        self.assertEqual(publish.missing_settings({"cf_project": "chip-fantasy"}),
                         ["Cloudflare account ID", "Cloudflare API token"])
        self.assertEqual(publish.missing_settings(
            {"cf_account_id": "a" * 32, "cf_api_token": "t", "cf_project": "Bad Name"}), ["project name"])


if __name__ == "__main__":
    unittest.main()
