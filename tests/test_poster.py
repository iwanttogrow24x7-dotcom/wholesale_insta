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

from PIL import Image

from poster import __main__ as app
from poster import data, designs, instagram, repo, schedule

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
        if tail == "content_publishing_limit":
            if s.read_only:
                return self.reply({"error": {"message": "Requires instagram_content_publish", "code": 10}}, 400)
            return self.reply({"data": [{"quota_usage": 0}]})
        if tail == "permissions":
            return self.reply({"data": [{"permission": "instagram_basic", "status": "granted"},
                                        {"permission": "instagram_content_publish", "status": "declined"}]})
        if tail == "assigned_instagram_accounts":
            return self.reply({"data": [{"id": "41", "username": "other"}, {"id": "42", "username": "shop"}]})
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
        shutil.copytree(SRC, self.root, ignore=shutil.ignore_patterns(
            ".git", "products", "designs", "state.json", "node_modules", "__pycache__"))
        sh = lambda *a: subprocess.run(a, cwd=self.root, check=True, capture_output=True)
        subprocess.run(["git", "init", "-q", "--bare", str(self.tmp / "remote")], check=True)
        sh("git", "init", "-q", "-b", "main")
        sh("git", "add", "-A")
        sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "start")
        sh("git", "remote", "add", "origin", str(self.tmp / "remote"))
        sh("git", "push", "-qu", "origin", "main")
        (self.root / "products").mkdir()
        self.web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        self.web.calls, self.web.published, self.web.boxes = [], [], 0
        self.web.reject_host, self.web.lose_reply, self.web.read_only = None, False, False
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        host = f"http://127.0.0.1:{self.web.server_port}"
        real = instagram.Instagram
        for p in (mock.patch.object(data, "ROOT", self.root), mock.patch.object(designs, "ROOT", self.root),
                  mock.patch.object(repo, "ROOT", self.root),
                  mock.patch.object(app, "ROOT", self.root), mock.patch.object(app, "wait_public"),
                  mock.patch.object(instagram, "Instagram",
                                    lambda t, v, h: real(t, v, h, host=host, wait=lambda s: None)),
                  mock.patch.dict(os.environ, {"IG_TOKEN": "FIRST", "GITHUB_REPOSITORY": "me/shop"})):
            p.start()
            self.addCleanup(p.stop)
        self.cfg = {**data.load_config(), "live": True, "handle": "@shop", "pictures_time": ""}

    def product(self, name, photos=("main.png",), details="Price: 192/piece\nMOQ: 8\nDelivery: Anywhere\n"):
        folder = self.root / "products" / name
        folder.mkdir(exist_ok=True)
        for photo in photos:
            im = Image.new("RGBA", (300, 400))
            im.paste((90, 60, 200, 255), (50, 50, 250, 350))
            im.save(folder / photo)
        (folder / "details.txt").write_text(details, "utf-8")
        return folder

    def fake_draw(self, p, cfg, out):
        out.mkdir(parents=True, exist_ok=True)
        files = [f"{i}.jpg" for i in range(1, len(p["photos"]) + 1)]
        for f in files:
            Image.new("RGB", (10, 10)).save(out / f)
        return files

    def design(self, *approve):
        with mock.patch.object(designs, "draw", self.fake_draw):
            designs.make(self.cfg)
        for name in approve:
            designs.decide(self.cfg, "approve", name)
        designs.write_page(self.cfg)

    def three_products(self):
        self.product("P1")
        self.product("P2", ["main.png", "Blue.png"])
        self.product("P3")
        self.design("P1", "P2", "P3")

    def go(self, force=True):
        app.cmd_run(self.cfg, force)
        return data.load_state()

    def test_posts_each_approved_product_once(self):
        self.three_products()
        for _ in range(4):
            state = self.go()
        self.assertEqual([p["status"] for p in state["posts"].values()], ["posted"] * 3)
        self.assertEqual(len(self.web.published), 3)
        kinds = [c[2].get("media_type") for c in self.web.calls if c[1].endswith("/media")]
        self.assertEqual(kinds, [None, None, None, "CAROUSEL", None])
        log = subprocess.run(["git", "--git-dir", str(self.tmp / "remote"), "log", "--format=%s", "main"],
                             capture_output=True, text=True).stdout
        self.assertIn("Posted P3", log)

    def test_video_in_the_morning_and_pictures_in_the_evening(self):
        self.cfg["pictures_time"] = "19:00"
        self.product("P1")
        self.product("P2")
        self.design("P1", "P2")
        for name in ("P1", "P2"):
            f = self.root / "designs" / name / "design.json"
            d = json.loads(f.read_text("utf-8"))
            (f.parent / "video.mp4").write_bytes(b"film")
            f.write_text(json.dumps({**d, "video": "video.mp4"}), "utf-8")
        def run(clock):
            class Clock(datetime):
                @classmethod
                def now(cls, tz=None):
                    return datetime.fromisoformat(clock + "+05:30").astimezone(tz)
            from poster import share
            with mock.patch.object(app, "datetime", Clock), mock.patch.object(share, "datetime", Clock):
                before = len(self.web.calls)
                try:
                    app.cmd_run(self.cfg)
                finally:
                    self.sent = [c[2].get("media_type", "PICTURE") for c in self.web.calls[before:] if c[1].endswith("/media")]
            return self.sent
        self.assertEqual(run("2027-01-02T10:50:00"), [])
        self.assertEqual(run("2027-01-02T11:04:00"), ["REELS"])
        self.assertEqual(run("2027-01-02T11:20:00"), [])
        self.assertEqual(run("2027-01-02T18:55:00"), [])
        self.web.reject_host = "http"  # Instagram refuses once, and the next run tries the pictures again
        with self.assertRaises(instagram.ApiError):
            run("2027-01-02T19:04:00")
        self.web.reject_host = None
        self.assertEqual(run("2027-01-02T19:14:00"), ["PICTURE"])
        self.assertEqual(run("2027-01-02T19:24:00"), [])
        self.assertEqual(run("2027-01-03T11:04:00"), ["REELS"])
        self.assertEqual(run("2027-01-03T23:30:00"), [])  # a missed evening waits for the next one
        self.assertEqual(run("2027-01-04T11:04:00"), [])
        self.assertEqual(run("2027-01-04T19:04:00"), ["PICTURE"])
        state = data.load_state()
        self.assertEqual([p["status"] for p in state["posts"].values()], ["posted"] * 2)
        self.assertEqual(len(self.web.published), 4)

    def test_lost_reply_does_not_post_twice(self):
        self.three_products()
        self.web.lose_reply = True
        with self.assertRaises(instagram.ApiError):
            self.go()
        state = self.go()
        self.assertEqual(state["posts"]["P1"]["status"], "posted")
        self.assertEqual(self.web.published, ["box1"])

    def test_second_host_is_used_and_token_is_hidden(self):
        self.three_products()
        self.web.reject_host = "raw.githubusercontent.com"
        with mock.patch("builtins.print") as out:
            self.assertEqual(self.go()["posts"]["P1"]["status"], "posted")
        self.assertNotIn("FIRST", str(out.call_args_list))

    def test_gives_up_after_three_tries_and_moves_on(self):
        self.three_products()
        self.web.reject_host = "http"
        for _ in range(3):
            with self.assertRaises(instagram.ApiError):
                self.go()
        self.web.reject_host = None
        state = self.go()
        self.assertEqual((state["posts"]["P1"]["status"], state["posts"]["P2"]["status"]), ("failed", "posted"))

    def test_posts_to_the_account_in_the_config(self):
        self.three_products()
        self.go()
        self.assertTrue(all("/42/" in c[1] for c in self.web.calls if c[0] == "POST"))
        self.cfg["handle"] = "@missing"
        with self.assertRaisesRegex(instagram.ApiError, "@other, @shop"):
            self.go()
        self.assertEqual(len(self.web.published), 1)

    def test_check_never_posts_and_finds_a_missing_permission(self):
        app.cmd_check(self.cfg)
        self.web.read_only = True
        with self.assertRaisesRegex(instagram.ApiError, "It allows: instagram_basic. Instagram said"):
            app.cmd_check(self.cfg)
        self.assertEqual({c[0] for c in self.web.calls}, {"GET"})

    def test_nothing_is_posted_without_approval(self):
        self.product("Pen box")
        self.design()
        self.assertEqual(self.go()["posts"], {})
        self.assertIn("## Waiting for your approval\n\n### Pen box", (self.root / "designs/README.md").read_text("utf-8"))
        designs.decide(self.cfg, "approve", "pen box")
        app.cmd_run({**self.cfg, "live": False}, True)
        self.assertEqual(self.web.published, [])
        self.assertEqual(self.go()["posts"]["Pen-box"]["status"], "posted")

    def test_a_change_after_approval_needs_a_new_approval(self):
        self.product("Pen box")
        self.design("Pen box")
        self.product("Pen box", details="Price: 5/piece\nMOQ: 8\nDelivery: Anywhere\n")
        self.assertEqual(self.go()["posts"], {})
        with self.assertRaisesRegex(data.SetupError, "new preview"):
            designs.decide(self.cfg, "approve", "Pen box")
        self.design()
        self.assertEqual(self.go()["posts"], {})
        self.assertIn("₹5 per piece", data.load_design("Pen-box")["caption"])

    def test_renamed_photos_do_not_stop_the_evening_pictures(self):
        folder = self.product("Pen box")
        self.design("Pen box")
        seen = data.load_design("Pen-box")
        state = {**data.load_state(), "posts": {"Pen-box": {"status": "waiting", "pictures_at": "2027-01-02T19:00:00+05:30"}}}
        data.save_state(state)
        (folder / "main.png").rename(folder / "Pen box 1.png")
        self.design()
        self.assertEqual(data.load_design("Pen-box"), seen)
        self.assertEqual(len(data.approved_products(self.cfg)), 1)
        self.product("Pen box", details="Price: 5/piece\nMOQ: 8\nDelivery: Anywhere\n")
        self.assertEqual(data.approved_products(self.cfg), [])

    def test_a_decision_only_counts_for_the_version_that_was_seen(self):
        self.product("Pen box")
        self.design()
        seen = data.load_design("Pen-box")["inputs"][:12]
        self.product("Pen box", details="Price: 5/piece\nMOQ: 8\nDelivery: Anywhere\n")
        self.design()
        with self.assertRaisesRegex(data.SetupError, "new preview"):
            designs.decide(self.cfg, "approve", "Pen box", seen)
        self.assertIsNone(data.load_design("Pen-box")["approved"])
        designs.decide(self.cfg, "approve", "Pen box", data.load_design("Pen-box")["inputs"][:12])
        self.assertEqual(len(data.approved_products(self.cfg)), 1)
        designs.decide(self.cfg, "hold", "Pen box")
        self.assertEqual(data.approved_products(self.cfg), [])

    def test_problems_are_explained_and_do_not_stop_others(self):
        self.product("Good")
        self.product("No price", details="MOQ: 8\nDelivery: Anywhere\n")
        (self.product("Rich") / "details.txt").write_bytes(b"{\\rtf1 Price: 1}")
        self.product("_COPY ME", details="")
        self.design("Good")
        page = (self.root / "designs/README.md").read_text("utf-8")
        self.assertIn("missing: Price, the unit", page)
        self.assertIn("rich text", page)
        self.assertNotIn("COPY", page.split("## Needs your help")[1].split("###")[1])
        self.assertEqual(list(self.go()["posts"]), ["Good"])

    @unittest.skipUnless(shutil.which("node"), "needs node and playwright")
    def test_real_template_makes_one_picture_per_photo(self):
        self.product("Pen box", ["main.png", "Sky blue 2.png", "IMG_2041.png"])
        self.assertEqual(designs.make(self.cfg), [])
        for f in data.load_design("Pen-box")["files"]:
            with Image.open(self.root / "designs/Pen-box" / f) as im:
                self.assertEqual((im.format, im.size), ("JPEG", (1080, 1080)))
        self.assertEqual(len(data.load_design("Pen-box")["files"]), 3)

    def test_too_many_photos_keeps_the_named_ones(self):
        self.product("Pen box", ["main.png", "Zebra.png", "inside.png"] + [f"Gemini_Generated_Image_ab{i:02}.png" for i in range(10)])
        self.design()
        p, design = data.load_product(self.root / "products/Pen box", self.cfg), data.load_design("Pen-box")
        self.assertEqual((len(p["photos"]), p["left_out"]), (10, [f"Gemini_Generated_Image_ab{i:02}.png" for i in (7, 8, 9)]))
        self.assertTrue({"main.png", "Zebra.png", "inside.png"} <= {f.name for f in p["photos"]})
        self.assertIn("ab09.png", design["notes"][0])

    def test_photo_names_say_what_they_show(self):
        self.product("Pen box", [f"Pen box {x}.png" for x in ("1", "2", "open 1", "open 2", "side", "table", "mix 1", "zoom", "size")])
        p = data.load_product(self.root / "products/Pen box", self.cfg)
        self.assertEqual([f.stem for f in p["photos"]], ["Pen box 1", "Pen box 2", "Pen box side", "Pen box open 1", "Pen box open 2"])
        self.assertEqual([designs.label(f, "Pen box") for f in p["photos"]], ["", "", "", "Inside", "Inside"])
        self.assertEqual([designs.is_detail(f, "Pen box") for f in p["photos"]], [False] * 3 + [True] * 2)
        self.assertEqual(len(p["left_out"]), 4)

    def test_a_folder_per_design(self):
        folder = self.product("Pouch", [])
        before = data.load_product(folder, self.cfg)["inputs"]
        for d in ("Batman", "Snow", "Hulk", "Elsa", "not used"):
            (folder / d).mkdir()
            for x in ("1", "side", "open"):
                Image.new("RGB", (9, 9)).save(folder / d / f"Pouch {d} {x}.png")
        p = data.load_product(folder, self.cfg)
        self.assertEqual(p["problems"], [])
        self.assertNotEqual(p["inputs"], before)
        self.assertEqual([designs.label(f, "Pouch") for f in p["photos"]], ["Batman", "Elsa", "Hulk", "Snow"] * 2 + ["Inside"] * 2)

    def test_several_background_colours(self):
        for text, theme in (("Purple, Blue, Brown", ""), ("Pink and Purple", ""), ("Mint green", "mint"), ("Black with yellow/grey (Batman)", ""),
                            ("Blue", "blue"), ("wibble", None), ("wibble, wobble", None)):
            self.assertEqual(data.background_of(text), theme, text)

    def test_unknown_backgrounds_are_explained(self):
        self.product("Pen box", ["main.png", "Red - bg pnik.png"])
        self.product("Good", ["main - bg purple.png"])
        self.product("Text", details="Price: 1/piece\nMOQ: 8\nDelivery: Anywhere\nBackground: wibble\n")
        self.design("Good")
        page = (self.root / "designs/README.md").read_text("utf-8")
        self.assertIn("Photo name 'Red - bg pnik.png': 'pnik' is not a colour I know. Did you mean pink?", page)
        self.assertIn("Background in details.txt: 'wibble' is not a colour I know", page)

    @unittest.skipUnless(shutil.which("node"), "needs node and playwright")
    def test_each_picture_gets_its_background(self):
        def colours(name, photos, extra=""):
            self.product(name, photos, "Price: 1/piece\nMOQ: 8\nDelivery: Anywhere\n" + extra)
            self.assertEqual(designs.make(self.cfg), [])
            out = []
            for f in data.load_design(name)["files"]:
                with Image.open(self.root / "designs" / name / f) as im:
                    r, g, b = im.getpixel((5, 5))
                    out.append("yellow" if b < 90 else "mint" if g > r and g > b else "lilac" if b > r > g else "other")
            return out
        photos = ["main - bg yellow.png", "Red - bg mint.png", "What's inside.png"]
        self.assertEqual(colours("A", photos, "Background: lilac\n"), ["yellow", "mint", "lilac"])
        self.assertEqual(colours("B", photos), ["yellow", "mint", "yellow"])
        self.assertEqual(colours("C", ["main.png", "Red.png"], "Background: mint\n"), ["mint", "mint"])


class Labels(unittest.TestCase):
    def test_camera_names_give_no_label(self):
        for name in ("IMG_2041.jpg", "20261226_1015.jpg", "main.png", "main 2.png", "image (3).png", "1.jpg",
                     "WhatsApp Image 2026-12-26 at 10.15.30.jpeg", "DSC00012.jpg", "Screenshot 2026-12-26.png"):
            self.assertEqual(designs.label(Path(name)), "", name)
        for name, text in (("sky blue 2.jpg", "Sky Blue"), ("Sky blue.jpg", "Sky blue"), ("hello kitty - bg pink.png", "Hello Kitty"), ("inside.png", "Inside"), ("Red.png", "Red"), ("pink_panda.jpg", "Pink Panda"),
                           ("Dark-green (2).png", "Dark-green"), ("Image print.png", "Image print")):
            self.assertEqual(designs.label(Path(name)), text)

    def test_inside_and_detail_photos_are_recognised_by_name(self):
        for name in ("What's inside.png", "inside_2.jpg", "Detail pocket.jpg", "Lid close-up.png", "Closeup.jpg"):
            self.assertTrue(designs.is_detail(Path(name)), name)
        for name in ("main.png", "Hello Kitty.png", "Insider blue.jpg", "Blue 2.jpg"):
            self.assertFalse(designs.is_detail(Path(name)), name)

    def test_background_in_the_photo_name(self):
        for name, want in (("Hello Kitty - bg mint.png", ("Hello Kitty", "mint")), ("main - bg yellow.png", ("main", "yellow")),
                           ("blue_2_BG_Peach.jpg", ("blue_2", "peach")), ("Blue - bg mint 2.jpg", ("Blue 2", "mint")),
                           ("Blue.jpg", ("Blue", None)), ("Kitty_bg_sky-blue.jpg", ("Kitty", "sky blue")), ("Kitty - bg.png", ("Kitty", ""))):
            self.assertEqual(data.split_name(Path(name)), want, name)
        self.assertEqual(designs.label(Path("Hello Kitty - bg mint.png")), "Hello Kitty")
        self.assertEqual(designs.label(Path("IMG_2041 - bg mint.png")), "")
        self.assertTrue(designs.is_detail(Path("What's inside - bg blue.png")))

    def test_any_colour_name_works(self):
        for name, want in (("purple", "lilac"), ("mint", "mint"), ("Sky Blue", "#87ceeb"), ("cream", "#fff1c9"), ("dark green", "#006400"),
                           ("pastel green", "#008000"), ("hot pink", "#ff69b4"), ("light mint", "mint"), ("pnik", None), ("very", None)):
            self.assertEqual(data.theme_of(name), want, name)

    def test_caption_names_the_size_once(self):
        p = {"name": "A5 diary", "size": "A5", "price": "1", "unit": "per piece", "moq": "4", "highlight": "",
             "delivery": "Anywhere", "delivery_note": ""}
        cfg = {"currency": "", "hashtags": [], "call_to_action": "DM", "handle": "@shop"}
        first = lambda **change: data.caption({**p, **change}, cfg).splitlines()[0]
        self.assertEqual(first(), "A5 diary")
        self.assertEqual(first(name="Diary"), "Diary A5")
        self.assertEqual(first(name="A50 diary"), "A50 diary A5")
        self.assertEqual(first(size=""), "A5 diary")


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

    def test_pictures_go_on_the_next_evening(self):
        cfg = {**self.cfg, "pictures_time": "19:00"}
        after = lambda t: schedule.pictures_time_after(cfg, self.at(t)).isoformat()
        self.assertEqual(after("2027-01-05T11:04:00"), "2027-01-05T19:00:00+05:30")
        self.assertEqual(after("2027-01-05T21:00:00"), "2027-01-06T19:00:00+05:30")

    def test_dated_row_goes_at_its_time_only(self):
        s, p = {"slots": [], "posts": {}}, {"id": "a", "post_at": self.at("2027-01-05T15:30:00")}
        self.assertIsNone(schedule.next_job(self.cfg, [p], s, self.at("2027-01-05T11:10:00")))
        self.assertEqual(schedule.next_job(self.cfg, [p], s, self.at("2027-01-05T15:37:00")), (p, None))


if __name__ == "__main__":
    unittest.main()
