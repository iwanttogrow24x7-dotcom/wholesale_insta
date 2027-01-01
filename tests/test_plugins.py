"""Runs the plug-ins and the form against pretend servers."""
import base64
import http.server
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from PIL import Image

from poster import __main__ as app
from poster import data, designs, instagram, intake, plugins, schedule, share, voice, web
from poster.apps import facebook, facebook_reel, instagram_reel, telegram, webhook
from poster.backdrops import cloudflare, gemini as gemini_picture
from poster.writers import gemini

CFG = {"api_version": "v26.0", "handle": "@shop", "call_to_action": "DM", "currency": "₹", "hashtags": [], "makers": {}, "apps": {}}


def picture(kind="PNG", **more):
    b = io.BytesIO()
    Image.new("RGB", (60, 80), (200, 30, 90)).save(b, kind, **more)
    return b.getvalue()


class Server(http.server.BaseHTTPRequestHandler):
    """Answers with server.answers[part of the path]. A value may be (code, body) or a list of answers in turn."""
    def handle_any(self, body=b""):
        s = self.server
        s.calls.append((self.command, self.path, dict(self.headers), body))
        answer = next((v for k, v in s.answers.items() if k in self.path), (404, {"error": "unknown path"}))
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        code, answer = answer if isinstance(answer, tuple) else (200, answer)
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(answer).encode())

    def do_GET(self):
        self.handle_any()

    def do_POST(self):
        self.handle_any(self.rfile.read(int(self.headers["Content-Length"])))

    def log_message(self, *a):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
        self.web.calls, self.web.answers = [], {}
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        self.host = f"http://127.0.0.1:{self.web.server_port}"
        for name in ("1.jpg", "2.jpg", "poster.jpg"):
            (self.tmp / name).write_bytes(picture("JPEG"))
        (self.tmp / "video.mp4").write_bytes(b"FILM" * 100)
        self.item = {"id": "Pen", "name": "Pen", "caption": "Pen & ink ₹5", "price": "5", "unit": "per piece", "moq": "4",
                     "pictures": [self.tmp / "1.jpg", self.tmp / "2.jpg"], "poster": self.tmp / "poster.jpg",
                     "video": self.tmp / "video.mp4", "urls": lambda files: [[f"https://a.test/{f.name}" for f in files],
                                                                             [f"https://b.test/{f.name}" for f in files]]}

    def point(self, module, name="HOST"):
        p = mock.patch.object(module, name, self.host)
        p.start()
        self.addCleanup(p.stop)

    def paths(self):
        return [c[1].split("?")[0].rsplit("/", 1)[-1] for c in self.web.calls]


class Apps(Base):
    PAGES = {"data": [{"id": "7", "name": "Void Star", "access_token": "PAGE"}, {"id": "8", "name": "Other", "access_token": "X"}]}

    def test_facebook_makes_one_post_with_all_pictures(self):
        self.point(facebook)
        self.web.answers = {"/me/accounts": self.PAGES, "/photos": [{"id": "p1"}, {"id": "p2"}], "/feed": {"id": "7_99"}}
        link = facebook.publish(self.item, CFG, {"page": "void star"}, {"FB_TOKEN": "USER"})
        self.assertEqual(link, "https://www.facebook.com/7_99")
        self.assertEqual(self.paths(), ["accounts", "photos", "photos", "feed"])
        from urllib.parse import parse_qs
        feed = parse_qs(self.web.calls[-1][3].decode())
        self.assertEqual((feed["message"], feed["access_token"]), (["Pen & ink ₹5"], ["PAGE"]))
        self.assertEqual(json.loads(feed["attached_media[1]"][0]), {"media_fbid": "p2"})
        self.assertIn(b'name="published"\r\n\r\nfalse', self.web.calls[1][3])
        self.assertTrue(all("USER" not in c[1] and "PAGE" not in c[1] for c in self.web.calls))

    def test_facebook_explains_a_wrong_page_and_a_missing_permission(self):
        self.point(facebook)
        self.web.answers = {"/me/accounts": self.PAGES, "/me/permissions": {"data": [{"permission": "pages_show_list", "status": "granted"}]}}
        with self.assertRaisesRegex(instagram.ApiError, "Void Star, Other"):
            facebook.check(CFG, {"page": ""}, {"FB_TOKEN": "USER"})
        with self.assertRaisesRegex(instagram.ApiError, "It allows: pages_show_list"):
            facebook.check(CFG, {"page": "7"}, {"FB_TOKEN": "USER"})

    def test_facebook_reel(self):
        self.point(facebook)
        self.point(facebook_reel, "UPLOAD")
        self.web.answers = {"/me/accounts": self.PAGES, "/video_reels": [{"video_id": "v1"}, {"success": True}], "/video-upload/": {"success": True},
                            "/v1?": [{"status": {"video_status": "processing"}}, {"status": {"video_status": "ready"}}]}
        link = facebook_reel.publish(self.item, CFG, {"page": "7"}, {"FB_TOKEN": "USER"}, wait=lambda s: None)
        self.assertEqual(link, "https://www.facebook.com/reel/v1")
        upload = self.web.calls[2]
        self.assertEqual(({k.lower(): v for k, v in upload[2].items()}["file_size"], upload[3]), ("400", b"FILM" * 100))
        self.assertIn(b"video_state=PUBLISHED", self.web.calls[3][3])

    def test_telegram_sends_video_and_pictures_together(self):
        self.point(telegram)
        self.web.answers = {"/sendMediaGroup": {"result": [{"message_id": 5, "chat": {"username": "shop"}}]}}
        link = telegram.publish({**self.item, "caption": "x" * 2000}, CFG, {"chat": "@shop"}, {"TELEGRAM_TOKEN": "T"})
        self.assertEqual(link, "https://t.me/shop/5")
        media = json.loads(re.search(rb'name="media"\r\n\r\n(.*?)\r\n', self.web.calls[0][3])[1])
        self.assertEqual([m["type"] for m in media], ["video", "photo", "photo"])
        self.assertEqual((len(media[0]["caption"]), "caption" in media[1]), (1024, False))
        self.assertEqual(self.web.calls[0][3].count(b"filename="), 3)

    def test_telegram_check_wants_an_administrator(self):
        self.point(telegram)
        self.web.answers = {"/getMe": {"result": {"id": 1, "username": "bot"}}, "/getChatMember": {"result": {"status": "member"}}}
        with self.assertRaisesRegex(data.SetupError, "Make the bot @bot an administrator of @shop"):
            telegram.check(CFG, {"chat": "@shop"}, {"TELEGRAM_TOKEN": "T"})

    def test_webhook_gets_public_addresses(self):
        self.web.answers = {"/hook": {"ok": True}}
        with mock.patch.object(webhook, "address", lambda s: self.host + "/hook"):
            webhook.publish(self.item, CFG, {}, {"WEBHOOK_URL": "x"})
        body = json.loads(self.web.calls[0][3])
        self.assertEqual((body["video"], body["pictures"][1]), ("https://a.test/video.mp4", "https://a.test/2.jpg"))
        with self.assertRaises(data.SetupError):
            webhook.check(CFG, {}, {"WEBHOOK_URL": "http://open.test"})

    def test_instagram_reel_uses_the_second_host_and_notices_a_lost_answer(self):
        ig = mock.Mock()
        ig.create_reel.side_effect = [instagram.ApiError("cannot fetch"), "box"]
        ig.publish.side_effect = instagram.ApiError("network problem")
        ig.status.return_value = ("PUBLISHED", "")
        with mock.patch.object(instagram_reel, "client", lambda c, s: ig):
            self.assertEqual(instagram_reel.publish(self.item, CFG, {}, {"IG_TOKEN": "T"}), "")
            self.assertEqual(ig.create_reel.call_args.args, ("https://b.test/video.mp4", "Pen & ink ₹5", "https://b.test/poster.jpg"))
            ig.create_reel.side_effect, ig.status.side_effect = ["box"], instagram.ApiError("network problem")
            with self.assertRaises(instagram.ApiError) as e:
                instagram_reel.publish(self.item, CFG, {}, {"IG_TOKEN": "T"})
            self.assertTrue(e.exception.maybe_sent)

    def test_errors_hide_secrets_and_know_if_a_post_may_be_out(self):
        self.web.answers = {"/a": (400, {"error": "bad token S/1 S%2F1"}), "/b": (502, "x")}
        with self.assertRaises(instagram.ApiError) as e:
            web.request(self.host + "/a", {}, hide=["S/1"], final=True)
        self.assertNotIn("S/1", str(e.exception))
        self.assertNotIn("S%2F1", str(e.exception))
        self.assertFalse(e.exception.maybe_sent)
        with self.assertRaises(instagram.ApiError) as e:
            web.request(self.host + "/b", {}, final=True)
        self.assertTrue(e.exception.maybe_sent)


class Makers(Base):
    P = {"id": "Pen", "name": "Gel pen", "size": "", "highlight": "", "notes": []}

    def test_every_plugin_can_be_loaded_and_keeps_its_contract(self):
        root = Path(plugins.__file__).parent
        for kind, call in (("apps", ("check", "publish")), ("writers", ("write",)), ("backdrops", ("make",)), ("videos", ("make",)),
                           ("voices", ("make",))):
            for f in (root / kind).glob("[a-z]*.py"):
                for c in call:
                    self.assertTrue(callable(getattr(plugins.load(kind, f.stem), c)), f)
        cfg = data.load_config()
        for name in cfg["apps"]:
            if name != "instagram":
                plugins.load("apps", name)
        with self.assertRaisesRegex(data.SetupError, "poster/apps/tiktok.py"):
            plugins.load("apps", "tiktok")

    def test_every_secret_of_a_plugin_reaches_its_workflow(self):
        root = Path(plugins.__file__).parent
        for kind, flow in (("apps", "instagram.yml"), ("writers", "designs.yml"), ("backdrops", "designs.yml"), ("videos", "designs.yml"),
                           ("voices", "designs.yml")):
            text = (data.ROOT / ".github/workflows" / flow).read_text()
            for f in (root / kind).glob("[a-z]*.py"):
                for names in getattr(plugins.load(kind, f.stem), "SECRETS", ()):
                    for n in names.split("|"):
                        self.assertIn(f"{n}: ${{{{ secrets.{n} }}}}", text, f)

    def words(self, answer):
        self.point(gemini)
        self.web.answers = {":generateContent": answer}
        with mock.patch.dict(os.environ, {"GEMINI_KEY": "K"}):
            return designs.words(self.P, {**CFG, "makers": {"writer": "gemini"}})

    def test_gemini_texts_are_used_but_never_its_numbers(self):
        text = json.dumps({"hook": "Only ₹99 today", "intro": "Smooth writing for every desk.", "video_prompt": "Slow turn", "backdrop_prompt": ""})
        got, notes = self.words({"candidates": [{"content": {"parts": [{"text": text}]}}]})
        self.assertEqual((got["hook"], got["intro"], got["video_prompt"], notes),
                         ("Buying for your shop?", "Smooth writing for every desk.", "Slow turn", []))
        self.assertTrue(got["backdrop_prompt"].startswith("Empty studio"))
        self.assertEqual({k.lower(): v for k, v in self.web.calls[0][2].items()}["x-goog-api-key"], "K")

    def test_a_broken_writer_does_not_stop_the_product(self):
        got, notes = self.words((429, {"error": "quota"}))
        self.assertEqual(got["hook"], "Buying for your shop?")
        self.assertIn("The writer gemini did not work", notes[0])
        self.assertIn("GEMINI_KEY is missing", designs.words(self.P, {**CFG, "makers": {"writer": "gemini"}})[1][0])

    def test_backdrops(self):
        pic = base64.b64encode(picture()).decode()
        self.point(cloudflare)
        self.point(gemini_picture)
        self.web.answers = {"/ai/run/": {"result": {"image": pic}}, ":generateContent": {"candidates": [{"content": {"parts": [{"inlineData": {"data": pic}}]}}]}}
        cloudflare.make("desk", self.tmp / "a.png", CFG, {"CLOUDFLARE_ACCOUNT": "1", "CLOUDFLARE_TOKEN": "T"})
        gemini_picture.make("desk", self.tmp / "b.png", CFG, {"GEMINI_KEY": "K"})
        self.assertIn(b'name="prompt"\r\n\r\ndesk', self.web.calls[0][3])
        self.assertEqual((self.tmp / "a.png").read_bytes(), (self.tmp / "b.png").read_bytes())

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_own_video_without_sound_becomes_a_reel(self):
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=320x240:d=1", str(self.tmp / "in.mov")], check=True)
        designs.own_video(self.tmp / "in.mov", self.tmp / "out.mp4")
        info = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height", "-of", "csv=p=0", str(self.tmp / "out.mp4")],
                              capture_output=True, text=True).stdout.split()
        self.assertEqual(info, ["h264,1080,1920", "aac"])
        with self.assertRaises(data.SetupError):
            designs.own_video(self.tmp / "video.mp4", self.tmp / "x.mp4")


class Voice(Base):
    def test_the_text_needs_hindi_words(self):
        cfg = {**data.load_config()}
        first, second = voice.script({"hindi_name": "मिरर शाइन डायरी", "hindi_feature": "चमकदार मिरर कवर"}, cfg)
        self.assertIn("पेश है मिरर शाइन डायरी, चमकदार मिरर कवर के साथ।", first)
        self.assertNotIn("{", first + second)
        for name, why in (("", "add Hindi name"), ("Mirror diary", "Hindi letters"), ("A5 डायरी", "Hindi letters")):
            with self.assertRaisesRegex(data.SetupError, why):
                voice.script({"hindi_name": name, "hindi_feature": "कवर"}, cfg)

    def sound(self, f):
        """The moments, in tenths of a second, at which something can be heard."""
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
        s = memoryview(raw).cast("h")
        return [n for n in range(len(s) // 800) if max(map(abs, s[n * 800:n * 800 + 800])) > 1000]

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_how_to_order_is_said_at_the_end(self):
        ff = lambda *a: subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *a], check=True)
        parts = [self.tmp / "0.wav", self.tmp / "1.wav"]
        for f, d in zip(parts, (3, 2)):
            ff("-f", "lavfi", "-i", f"sine=300:d={d}:r=24000", str(f))
        film = self.tmp / "film.mp4"
        for length, begin in ((12, 62), (6.5, 36)):
            ff("-f", "lavfi", "-i", f"testsrc=s=108x192:d={length}:r=30", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-bf", "0", str(film))
            voice.add(film, parts, self.tmp / "out.mp4")
            heard = self.sound(self.tmp / "out.mp4")
            self.assertAlmostEqual(voice.seconds(self.tmp / "out.mp4"), length, delta=0.1)
            self.assertAlmostEqual(heard[0], 3, delta=1)
            self.assertAlmostEqual(next(b for a, b in zip(heard, heard[1:]) if b - a > 1), begin, delta=1)
        ff("-f", "lavfi", "-i", "testsrc=s=108x192:d=4:r=30", str(film))
        with self.assertRaisesRegex(data.SetupError, "too short"):
            voice.add(film, parts, self.tmp / "out.mp4")


class Follow(Base):
    def setUp(self):
        super().setUp()
        self.now = datetime.now(timezone.utc)
        self.state = {"posts": {"Pen": {"status": "posted", "at": self.now.isoformat()}}, "slots": [], "apps": {}}
        self.cfg = {**CFG, "apps": {"instagram": {"on": True}, "good": {"on": True}, "bad": {"on": True}, "off": {"on": False}}}
        self.good, self.bad = mock.Mock(SECRETS=(), NEEDS_VIDEO=False), mock.Mock(SECRETS=(), NEEDS_VIDEO=False)
        self.good.publish.return_value = "link"
        self.bad.publish.side_effect = instagram.ApiError("refused")
        self.saved = []
        p = mock.patch.object(plugins, "load", lambda kind, name: {"good": self.good, "bad": self.bad}[name])
        p.start()
        self.addCleanup(p.stop)

    def go(self):
        save = lambda s, m: self.saved.append((m, json.dumps(s)))
        return share.follow(self.cfg, self.state, [{"id": "Pen", "name": "Pen"}], save, lambda p: self.item, self.now)

    def test_each_app_once_and_a_failure_stops_after_three_tries(self):
        for _ in range(5):
            self.go()
        self.assertEqual((self.good.publish.call_count, self.bad.publish.call_count), (1, 3))
        self.assertEqual(self.state["apps"]["bad"]["Pen"]["status"], "failed")
        self.assertIn("sending", self.saved[0][0])  # saved before anything goes out

    def test_an_unsure_post_is_never_repeated(self):
        e = instagram.ApiError("network problem")
        e.maybe_sent = True
        self.bad.publish.side_effect = e
        self.assertIn("may be out already", self.go()[0])
        self.state["apps"]["good"]["Pen"]["status"] = "sending"  # a run that was cut off
        self.assertIn("a run stopped", self.go()[0])
        self.assertEqual(self.go(), [])
        self.assertEqual((self.good.publish.call_count, self.bad.publish.call_count), (1, 1))

    def test_old_products_do_not_go_to_a_new_app(self):
        self.state["posts"]["Pen"]["at"] = (self.now - timedelta(days=3)).isoformat()
        self.assertEqual(self.go(), [])
        self.assertEqual(self.state["apps"], {})

    def test_only_video_apps_go_before_the_pictures(self):
        self.good.NEEDS_VIDEO = True
        self.state["posts"]["Pen"].update(status="waiting", pictures_at=self.now.isoformat())
        names = lambda: [x[1] for x in share.due(self.cfg, self.state, [{"id": "Pen"}], self.now)]
        self.assertEqual(names(), ["good"])
        self.state["posts"]["Pen"]["status"] = "posted"
        self.assertEqual(names(), ["good", "bad"])

    def test_other_apps_work_with_instagram_off(self):
        self.cfg["apps"]["instagram"]["on"] = False
        state, p = {"posts": {}, "slots": [], "apps": {}}, {"id": "Pen", "name": "Pen"}
        with mock.patch.object(app, "save"):
            app.lead(self.cfg, state, [p], (p, "slot"))
        self.assertEqual((state["posts"]["Pen"]["status"], state["slots"]), ("released", ["slot"]))
        self.assertTrue(schedule.finished(state, p))
        self.assertEqual([x[1] for x in share.due(self.cfg, state, [p], datetime.now(timezone.utc))], ["good", "bad"])


class Form(Base):
    A, B, C = (f"https://github.com/user-attachments/assets/{c * 8}-1111-2222-3333-444444444444" for c in "abc")

    def body(self, photos, name="Fur / unicorn diary", price="158"):
        return (f"### Product name\r\n\r\n{name}\r\n\r\n### Photos\r\n\r\n{photos}\r\n\r\n### Price\r\n\r\n{price}\r\n\r\n### MOQ\r\n\r\n4\r\n\r\n"
                "### Delivery\r\n\r\nDelivery anywhere\r\n\r\n### Delivery note\r\n\r\nCharges extra\r\n\r\n### Size\r\n\r\n_No response_\r\n")

    def add(self, body):
        (self.tmp / "products").mkdir(exist_ok=True)
        files = {self.A: self.with_place(), self.B: picture(), self.C: b"\0\0\0\x18ftypmp42"}
        with mock.patch.object(data, "ROOT", self.tmp), mock.patch.object(data, "load_config", lambda: {"timezone": "Asia/Kolkata"}):
            return intake.add(body, files.__getitem__)

    def with_place(self):
        exif = Image.Exif()
        exif[0x010F] = "PhoneMaker"
        exif.get_ifd(0x8825)[1] = "N"
        return picture("JPEG", exif=exif)

    def test_a_form_becomes_a_product_folder(self):
        name = self.add(self.body(f'<img width="100" alt="IMG_2041 - bg mint" src="{self.A}" />\n![Hello Kitty]({self.B})\n{self.C}'))
        folder = self.tmp / "products" / name
        self.assertEqual(name, "Fur unicorn diary")
        self.assertEqual(sorted(f.name for f in folder.iterdir()), ["Hello Kitty.jpg", "details.txt", "main - bg mint.jpg", "video.mp4"])
        self.assertIn("Price: 158/piece\nMOQ: 4\n", (folder / "details.txt").read_text("utf-8"))
        with Image.open(folder / "main - bg mint.jpg") as im:
            self.assertEqual(len(im.getexif()), 0)

    def test_mistakes_are_explained_and_leave_nothing_behind(self):
        for body, why in ((self.body("none https://evil.test/x.png"), "no photo"), (self.body(f"![]({self.A})", name="???"), "English letters"),
                          (self.body(f"![]({self.A})", price="cheap/piece"), "missing: Price"), (self.body(f"{self.C}"), "no photos")):
            with self.assertRaisesRegex(data.SetupError, why):
                self.add(body)
        self.assertEqual(list((self.tmp / "products").iterdir()), [])
        self.add(self.body(f"![]({self.A})"))
        with self.assertRaisesRegex(data.SetupError, "already"):
            self.add(self.body(f"![]({self.A})", name="fur unicorn DIARY"))

    def test_names_cannot_leave_the_folder(self):
        self.assertEqual(intake.safe("../../x\n.github/y"), "x github y")


if __name__ == "__main__":
    unittest.main()
