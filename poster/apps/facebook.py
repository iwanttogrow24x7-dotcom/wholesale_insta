"""The pictures as one post on a Facebook Page. Settings: "page" is the Page's name or number."""
import json

from ..instagram import ApiError
from ..web import request

SECRETS = ("FB_TOKEN|IG_TOKEN",)
HOST = "https://graph.facebook.com"


def page(cfg, app, secrets):
    """Returns the Page's id, name and own token."""
    token = secrets["FB_TOKEN"]
    # In a header, a token cannot end up in an address or a log.
    found = request(f"{HOST}/{cfg['api_version']}/me/accounts?fields=id,name,access_token&limit=100",
                    headers={"Authorization": f"Bearer {token}"}, hide=[token]).get("data", [])
    want = str(app.get("page", "")).strip().lower()
    match = [x for x in found if want in (x["id"], x["name"].lower())] if want else found
    if len(match) != 1 or not match[0].get("access_token"):
        names = ", ".join(x["name"] for x in found) or "no Facebook Page"
        raise ApiError(f"The token gives access to {names}. Write the right one as \"page\" in config.json, or make a "
                       "token for that Page with pages_show_list, pages_read_engagement and pages_manage_posts.")
    return match[0]


def check(cfg, app, secrets):
    p, token = page(cfg, app, secrets), secrets["FB_TOKEN"]
    rows = request(f"{HOST}/{cfg['api_version']}/me/permissions", headers={"Authorization": f"Bearer {token}"}, hide=[token])
    given = [r["permission"] for r in rows.get("data", []) if r.get("status") == "granted"]
    if "pages_manage_posts" not in given:
        raise ApiError(f"The token cannot post to Pages. It allows: {', '.join(given) or 'nothing'}.")
    return f"Page {p['name']}"


def publish(item, cfg, app, secrets):
    p = page(cfg, app, secrets)
    base, token = f"{HOST}/{cfg['api_version']}/{p['id']}", p["access_token"]
    ids = [request(f"{base}/photos", {"published": "false", "access_token": token}, files={"source": f}, hide=[token])["id"]
           for f in item["pictures"]]
    body = {"message": item["caption"], "access_token": token}
    body |= {f"attached_media[{i}]": json.dumps({"media_fbid": x}) for i, x in enumerate(ids)}
    post = request(f"{base}/feed", body, hide=[token], final=True)
    return f"https://www.facebook.com/{post['id']}"
