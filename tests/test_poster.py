"""Runs the whole flow against a pretend Instagram and a local git remote."""
import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from poster import __main__ as app
from poster import data, instagram, render, schedule

SRC = Path(__file__).resolve().parent.parent


class Fake(http.server.BaseHTTPRequestHandler):
    def reply(self, body, code=200):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def handle_any(self, params, path):
        s = self.server
        s.calls.append((self.command, path, params))
        tail = path.rsplit("/", 1)[-1]
        if tail == "refresh_access_token":
            return self.reply({"access_token": "RENEWED", "expires_in": 5184000})
        if tail == "me":
            return self.reply({"user_id": "42", "username": "shop"})
        if tail == "media":
            url = params.get("image_url") or params.get("video_url") or ""
            if s.reject_host and s.reject_host in url:
                return self.reply({"error": {"message": f"bad media {params['access_token']}", "code": 9004}}, 400)
            s.boxes += 1
            return self.reply({"id": f"box{s.boxes}"})
        if tail == "media_publish":
            box = params["creation_id"]
            s.published.append(box)
            if s.lose_reply:
                s.lose_reply = False
                return self.reply({"error": {"message": "temporary", "code": 2}}, 500)
            return self.reply({"id": "post-" + box})
        if tail.startswith("box"):
            return self.reply({"status_code": "PUBLISHED" if tail in s.published else "FINISHED"})
        return self.reply({"permalink": "https://instagram.test/p/1"})

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        self.handle_any(dict(urllib.parse.parse_qsl(u.query)), u.path)

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        self.handle_any(dict(urllib.parse.parse_qsl(body)), self.path)

    def log_message(self, *a):
        pass


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = self.tmp / "repo"
        shutil.copytree(SRC, self.root, ignore=shutil.ignore_patterns(".git", "previews", "__pycache__"))
        sh = lambda *a: subprocess.run(a, cwd=self.root, check=True, capture_output=True)
        subprocess.run(["git", "init", "-q", "--bare", str(self.tmp / "remote")], check=True)
        sh("git", "init", "-q", "-b", "main")
        sh("git", "add", "-A")
        sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "start")
        sh("git", "remote", "add", "origin", str(self.tmp / "remote"))
        sh("git", "push", "-qu", "origin", "main")
        csv = (SRC / "tests/products.csv").read_text("utf-8").replace("SAMPLE-", "P")
        (self.root / "products.csv").write_text(csv, "utf-8")
        self.web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        self.web.calls, self.web.published, self.web.boxes = [], [], 0
        self.web.reject_host, self.web.lose_reply = None, False
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        host = f"http://127.0.0.1:{self.web.server_port}"
        real = instagram.Instagram
        for p in (mock.patch.object(data, "ROOT", self.root), mock.patch.object(render, "ROOT", self.root),
                  mock.patch.object(app, "ROOT", self.root), mock.patch.object(app, "wait_public"),
                  mock.patch.object(instagram, "Instagram",
                                    lambda t, v: real(t, v, host=host, wait=lambda s: None)),
                  mock.patch.dict(os.environ, {"IG_TOKEN": "FIRST", "GITHUB_REPOSITORY": "me/shop"})):
            p.start()
            self.addCleanup(p.stop)
        self.cfg = {**data.load_config(), "live": True, "handle": "@shop"}

    def go(self, force=True):
        app.cmd_run(self.cfg, force)
        return data.load_state()

    def test_posts_all_formats_once_and_cleans_up(self):
        for _ in range(4):
            state = self.go()
        self.assertEqual([p["status"] for p in state["posts"].values()], ["posted"] * 3)
        self.assertEqual(len(self.web.published), 3)
        kinds = [c[2].get("media_type") for c in self.web.calls if c[1].endswith("/media")]
        self.assertEqual(kinds, [None, "REELS", None, None, "CAROUSEL"])
        self.assertEqual(list((self.root / "media").glob("*")), [])
        log = subprocess.run(["git", "--git-dir", str(self.tmp / "remote"), "log", "--format=%s", "main"],
                             capture_output=True, text=True).stdout
        self.assertIn("Posted P3", log)

    def test_lost_reply_does_not_post_twice(self):
        self.web.lose_reply = True
        with self.assertRaises(instagram.ApiError):
            self.go()
        state = self.go()
        self.assertEqual(state["posts"]["P1"]["status"], "posted")
        self.assertEqual(self.web.published, ["box1"])

    def test_second_host_is_used_and_token_is_hidden(self):
        self.web.reject_host = "raw.githubusercontent.com"
        with mock.patch("builtins.print") as out:
            self.assertEqual(self.go()["posts"]["P1"]["status"], "posted")
        self.assertNotIn("FIRST", str(out.call_args_list))

    def test_gives_up_after_three_tries_and_moves_on(self):
        self.web.reject_host = "http"
        for _ in range(3):
            with self.assertRaises(instagram.ApiError):
                self.go()
        self.web.reject_host = None
        state = self.go()
        self.assertEqual((state["posts"]["P1"]["status"], state["posts"]["P2"]["status"]), ("failed", "posted"))

    def test_token_is_renewed_sealed_and_reused(self):
        self.go()
        s = data.load_state()
        self.assertEqual(len(s["posts"]), 1)
        s["token"] = {**s["token"], "since": (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()}
        data.save_state(s)
        self.go()
        self.assertNotIn("RENEWED", (self.root / "state.json").read_text())
        self.go()
        self.assertEqual(self.web.calls[-1][2]["access_token"], "RENEWED")
        s = data.load_state()
        del s["posts"]["P1"]
        data.save_state(s)
        with mock.patch.dict(os.environ, {"IG_TOKEN": "REPLACED"}):
            self.go()
        self.assertEqual(self.web.calls[-1][2]["access_token"], "REPLACED")

    def test_practice_mode_and_samples_never_post(self):
        app.cmd_run({**self.cfg, "live": False}, True)
        shutil.copy(SRC / "tests/products.csv", self.root)
        with self.assertRaises(data.SetupError):
            self.go()
        self.assertEqual(self.web.calls, [])


class Times(unittest.TestCase):
    cfg = {"timezone": "Asia/Kolkata", "post_times": ["11:00", "23:00"], "late_limit_hours": 4}

    def at(self, text):
        return datetime.fromisoformat(text + "+05:30")

    def test_slots(self):
        s = {"slots": [], "posts": {}}
        slot = lambda t: schedule.open_slot(self.cfg, s, self.at(t))
        self.assertIsNone(slot("2027-01-05T10:59:00"))
        self.assertEqual(slot("2027-01-05T11:40:00"), "2027-01-05T11:00:00+05:30")
        self.assertIsNone(slot("2027-01-05T16:00:00"))
        self.assertEqual(slot("2027-01-06T01:00:00"), "2027-01-05T23:00:00+05:30")
        s["slots"].append("2027-01-05T11:00:00+05:30")
        self.assertIsNone(slot("2027-01-05T12:00:00"))

    def test_dated_row_goes_at_its_time_only(self):
        s, p = {"slots": [], "posts": {}}, {"id": "a", "post_at": self.at("2027-01-05T15:30:00")}
        self.assertIsNone(schedule.next_job(self.cfg, [p], s, self.at("2027-01-05T11:10:00")))
        self.assertEqual(schedule.next_job(self.cfg, [p], s, self.at("2027-01-05T15:37:00")), (p, None))


if __name__ == "__main__":
    unittest.main()
