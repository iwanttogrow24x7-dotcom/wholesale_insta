"""Small client for the official Instagram API with Unified Login."""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

HOST = "https://graph.facebook.com"


class ApiError(Exception):
    pass


class Instagram:
    def __init__(self, token, version, handle, host=HOST, wait=time.sleep):
        self.token, self.base, self.wait = token, f"{host}/{version}", wait
        self.handle = handle.lstrip("@").lower()
        self._account = None

    def call(self, method, url, **params):
        body = urllib.parse.urlencode({**params, "access_token": self.token})
        if method == "GET":
            req = urllib.request.Request(f"{url}?{body}")
        else:
            req = urllib.request.Request(url, data=body.encode(), method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")
            try:
                err = json.loads(text)["error"]
                text = f"{err.get('message')} (code {err.get('code')}/{err.get('error_subcode')})"
            except (ValueError, KeyError, TypeError):
                pass
            raise ApiError(self.clean(f"HTTP {e.code}: {text[:400]}")) from None
        except (OSError, ValueError) as e:
            raise ApiError(self.clean(f"network problem: {e}")) from None

    def clean(self, text):
        return text.replace(self.token, "***").replace(urllib.parse.quote(self.token), "***")

    def account(self):
        """The Instagram account named in config.json. The token itself belongs to a system user."""
        if not self._account:
            found = self.call("GET", f"{self.base}/me/assigned_instagram_accounts",
                              fields="id,username", limit=100).get("data", [])
            match = [a for a in found if a.get("username", "").lower() == self.handle]
            if not match:
                names = ", ".join("@" + a.get("username", "?") for a in found) or "no Instagram account"
                raise ApiError(f"The token gives access to {names}, but config.json says @{self.handle}. "
                               "Correct the handle, or generate the token again and select that account.")
            self._account = match[0]
        return self._account

    def can_publish(self):
        """Raises an error that lists what the token may do, if publishing is not part of it."""
        try:
            self.call("GET", f"{self.base}/{self.account()['id']}/content_publishing_limit")
        except ApiError as e:
            rows = self.call("GET", f"{self.base}/me/permissions").get("data", [])
            given = ", ".join(r["permission"] for r in rows if r.get("status") == "granted") or "nothing"
            raise ApiError(f"The token cannot publish. It allows: {given}. Instagram said: {e}") from None

    def status(self, container):
        r = self.call("GET", f"{self.base}/{container}", fields="status_code,status")
        return r.get("status_code"), r.get("status", "")

    def wait_ready(self, container, minutes=10):
        # Meta asks for about one check a minute; the first ones are quicker for images.
        for pause in [5, 15, 40] + [60] * minutes:
            code, detail = self.status(container)
            if code in ("FINISHED", "PUBLISHED"):
                return code
            if code in ("ERROR", "EXPIRED"):
                raise ApiError(f"Instagram rejected the media: {code} {detail}")
            self.wait(pause)
        raise ApiError("Instagram is still processing the media")

    def create(self, urls, caption, alt=""):
        media = f"{self.base}/{self.account()['id']}/media"
        if len(urls) > 1:
            kids = [self.call("POST", media, image_url=u, is_carousel_item="true", alt_text=alt)["id"] for u in urls]
            for k in kids:
                self.wait_ready(k)
            box = self.call("POST", media, media_type="CAROUSEL", children=",".join(kids), caption=caption)["id"]
        else:
            box = self.call("POST", media, image_url=urls[0], caption=caption, alt_text=alt)["id"]
        self.wait_ready(box)
        return box

    def create_reel(self, video, caption, cover=""):
        media = f"{self.base}/{self.account()['id']}/media"
        extra = {"cover_url": cover} if cover else {}
        box = self.call("POST", media, media_type="REELS", video_url=video, caption=caption, share_to_feed="true", **extra)["id"]
        self.wait_ready(box)
        return box

    def publish(self, container):
        return self.call("POST", f"{self.base}/{self.account()['id']}/media_publish", creation_id=container)["id"]

    def permalink(self, media_id):
        return self.call("GET", f"{self.base}/{media_id}", fields="permalink").get("permalink", "")

