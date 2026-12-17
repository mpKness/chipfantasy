"""Drive export against a fake Google (no network)."""

import json
import os
import tempfile
import time
import unittest
import urllib.parse
from unittest import mock

from server import config, gdrive

CLIENT_JSON = json.dumps({"installed": {
    "client_id": "123456789012-abc.apps.googleusercontent.com",
    "client_secret": "GOCSPX-secret",
}})
FOLDER = "18ot9jZOqfGRqFSAq1jMOYvFar1_TSIat"


class FakeResponse:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body
        self.text = json.dumps(body)
        self.content = self.text.encode()

    def json(self):
        return self._body


class FakeGoogle:
    """Just enough of OAuth + Drive v3 for the export code."""

    def __init__(self):
        self.files = {}   # id -> {name, mimeType, parents, content}
        self.calls = []
        self.visible_folders = {FOLDER: "Bottle Drop"}
        self.next_id = 1

    def post(self, url, data=None, timeout=None):
        self.calls.append(("POST", url))
        if url == gdrive.TOKEN_URL:
            body = {"access_token": "at-1", "expires_in": 3600,
                    "scope": "https://www.googleapis.com/auth/drive.file openid"}
            if data["grant_type"] == "authorization_code":
                body["refresh_token"] = "rt-1"
            return FakeResponse(200, body)
        return FakeResponse(200, {})

    def request(self, method, url, headers=None, params=None, json=None, data=None, timeout=None):
        self.calls.append((method, url))
        params = params or {}
        if url.endswith("/about"):
            return FakeResponse(200, {"user": {"emailAddress": "me@example.com"}})
        if method == "GET" and "/files/" in url:
            fid = url.rsplit("/", 1)[1]
            if fid in self.visible_folders:
                return FakeResponse(200, {"id": fid, "name": self.visible_folders[fid],
                                          "mimeType": gdrive.FOLDER_MIME, "webViewLink": "https://x/f"})
            return FakeResponse(404, {"error": {"message": f"File not found: {fid}."}})
        if method == "GET" and url.endswith("/files"):
            q = params["q"]
            hits = [dict(id=i, name=f["name"], webViewLink=f"https://x/{i}") for i, f in self.files.items()
                    if f"name = '{f['name']}'" in q and f"'{f['parents'][0]}' in parents" in q
                    and ((f"mimeType = '{gdrive.SHEET_MIME}'" in q) == (f["mimeType"] == gdrive.SHEET_MIME))]
            return FakeResponse(200, {"files": hits})
        if url.startswith(gdrive.UPLOAD):
            meta, content = self._parse(data)
            if method == "POST":
                fid = f"file{self.next_id}"
                self.next_id += 1
                self.files[fid] = {"name": meta["name"], "parents": meta["parents"],
                                   "mimeType": meta.get("mimeType", "text/csv"), "content": content}
            else:
                fid = url.rsplit("/", 1)[1]
                self.files[fid]["content"] = content
            return FakeResponse(200, {"id": fid, "name": self.files[fid]["name"], "webViewLink": f"https://x/{fid}"})
        if method == "POST" and url.endswith("/files"):
            self.visible_folders["newfolder"] = json["name"]
            return FakeResponse(200, {"id": "newfolder", "name": json["name"], "webViewLink": "https://x/n"})
        raise AssertionError(f"unexpected {method} {url}")

    @staticmethod
    def _parse(body: bytes):
        parts = body.split(b"\r\n\r\n")
        meta = json.loads(parts[1].split(b"\r\n")[0])
        content = parts[2].rsplit(b"\r\n--", 1)[0]
        return meta, content


class DriveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            mock.patch.object(config, "DATA_DIR", self.tmp.name),
            mock.patch.object(config, "SETTINGS_FILE", os.path.join(self.tmp.name, "settings.json")),
        ]
        for p in self.patches:
            p.start()
        self.google = FakeGoogle()
        self.http = mock.patch.object(gdrive, "http", self.google)
        self.http.start()
        gdrive._pending.clear()

    def tearDown(self):
        self.http.stop()
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def write_csv(self, name, text):
        with open(os.path.join(self.tmp.name, name), "w", encoding="utf-8") as f:
            f.write(text)

    def sign_in(self):
        gdrive.save_client(CLIENT_JSON)
        url = gdrive.login_url("http://localhost:8000/api/drive/callback")
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(q["scope"][0].split()[0], "https://www.googleapis.com/auth/drive.file")
        self.assertEqual(q["code_challenge_method"][0], "S256")
        gdrive.finish_login("code-1", q["state"][0])

    def test_parse_client_rejects_web_clients_and_junk(self):
        with self.assertRaises(gdrive.DriveError):
            gdrive.parse_client("not json")
        with self.assertRaises(gdrive.DriveError):
            gdrive.parse_client(json.dumps({"web": json.loads(CLIENT_JSON)["installed"]}))
        self.assertEqual(gdrive.project_number(json.loads(CLIENT_JSON)["installed"]["client_id"]), "123456789012")

    def test_folder_id_from_link(self):
        link = f"https://drive.google.com/drive/folders/{FOLDER}?usp=sharing"
        self.assertEqual(gdrive.folder_id_from(link), FOLDER)
        self.assertEqual(gdrive.folder_id_from(FOLDER), FOLDER)
        with self.assertRaises(gdrive.DriveError):
            gdrive.folder_id_from("hello")

    def test_sign_in_saves_refresh_token_and_email(self):
        self.sign_in()
        st = gdrive.status()
        self.assertTrue(st["signed_in"])
        self.assertEqual(st["email"], "me@example.com")
        self.assertEqual(st["folder_id"], FOLDER)

    def test_unknown_state_is_refused(self):
        gdrive.save_client(CLIENT_JSON)
        with self.assertRaises(gdrive.DriveError):
            gdrive.finish_login("code", "made-up")

    def test_export_creates_then_updates_in_place(self):
        self.sign_in()
        self.write_csv("players.csv", "name,points\nA,1\n")
        out = gdrive.export(["players", "draft_grades"], "csv")
        by = {r["dataset"]: r for r in out["results"]}
        self.assertEqual(by["players"]["action"], "created")
        self.assertEqual(by["players"]["name"], "players.csv")
        self.assertEqual(by["draft_grades"]["action"], "skipped")

        self.write_csv("players.csv", "name,points\nA,2\n")
        out = gdrive.export(["players"], "csv")
        self.assertEqual(out["results"][0]["action"], "updated")
        self.assertEqual(len(self.google.files), 1)
        self.assertEqual(next(iter(self.google.files.values()))["content"], b"name,points\nA,2\n")

    def test_sheets_are_separate_from_csvs(self):
        self.sign_in()
        self.write_csv("players.csv", "name,points\nA,1\n")
        gdrive.export(["players"], "csv")
        out = gdrive.export(["players"], "sheets")
        self.assertEqual(out["results"][0]["action"], "created")
        sheet = [f for f in self.google.files.values() if f["mimeType"] == gdrive.SHEET_MIME]
        self.assertEqual(sheet[0]["name"], "players")
        self.assertEqual(gdrive.export(["players"], "sheets")["results"][0]["action"], "updated")

    def test_folder_the_app_cannot_see(self):
        self.sign_in()
        self.google.visible_folders.clear()
        self.write_csv("players.csv", "a\n1\n")
        with self.assertRaises(gdrive.FolderNotAccessible):
            gdrive.export(["players"], "csv")

    def test_expired_access_token_is_refreshed(self):
        self.sign_in()
        tok = json.load(open(gdrive.token_file()))
        tok["expires_at"] = time.time() - 10
        json.dump(tok, open(gdrive.token_file(), "w"))
        self.assertEqual(gdrive.access_token(), "at-1")
        self.assertEqual(json.load(open(gdrive.token_file()))["refresh_token"], "rt-1")

    def test_not_signed_in(self):
        with self.assertRaises(gdrive.NotSignedIn):
            gdrive.access_token()


if __name__ == "__main__":
    unittest.main()
