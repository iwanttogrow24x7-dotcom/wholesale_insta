"""Small client for the official Instagram API with Instagram Login."""
import base64
import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from cryptography.fernet import Fernet, InvalidToken

HOST = "https://graph.instagram.com"


class ApiError(Exception):
    pass


class Instagram:
    def __init__(self, token, version, host=HOST, wait=time.sleep):
        self.token, self.base, self.host, self.wait = token, f"{host}/{version}", host, wait
        self._me = None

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

    def me(self):
        if not self._me:
            r = self.call("GET", f"{self.base}/me", fields="user_id,username")
            self._me = r["data"][0] if "data" in r else r
        return self._me

    def refresh(self):
        return self.call("GET", f"{self.host}/refresh_access_token", grant_type="ig_refresh_token")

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

    def create(self, kind, urls, caption, alt=""):
        media = f"{self.base}/{self.me()['user_id']}/media"
        if kind == "reel":
            box = self.call("POST", media, media_type="REELS", video_url=urls[0],
                            caption=caption, share_to_feed="true")["id"]
        elif kind == "carousel":
            kids = [self.call("POST", media, image_url=u, is_carousel_item="true", alt_text=alt)["id"] for u in urls]
            for k in kids:
                self.wait_ready(k)
            box = self.call("POST", media, media_type="CAROUSEL", children=",".join(kids), caption=caption)["id"]
        else:
            box = self.call("POST", media, image_url=urls[0], caption=caption, alt_text=alt)["id"]
        self.wait_ready(box)
        return box

    def publish(self, container):
        return self.call("POST", f"{self.base}/{self.me()['user_id']}/media_publish", creation_id=container)["id"]

    def permalink(self, media_id):
        return self.call("GET", f"{self.base}/{media_id}", fields="permalink").get("permalink", "")


# The renewed token is kept in the repo, encrypted with a key made from the first token.
# That first token exists only in GitHub's secret store, so one secret is enough.
def _box(secret):
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"instagram-autoposter:" + secret.encode()).digest()))


def seal(secret, token):
    return _box(secret).encrypt(token.encode()).decode()


def unseal(secret, sealed):
    try:
        return _box(secret).decrypt(sealed.encode()).decode()
    except InvalidToken:
        raise ApiError("The saved token cannot be read. Generate a new one and update IG_TOKEN.") from None


def fingerprint(secret):
    """Tells one token from another without revealing it."""
    return hashlib.sha256(b"instagram-autoposter-mark:" + secret.encode()).hexdigest()[:12]
