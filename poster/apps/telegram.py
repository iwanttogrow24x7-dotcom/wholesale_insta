"""The pictures, and the video if there is one, in a Telegram channel. Settings: "chat" is the channel, such as @myshop."""
import json

from ..data import SetupError
from ..web import request

SECRETS = ("TELEGRAM_TOKEN",)
HOST = "https://api.telegram.org"
CAPTION_LIMIT = 1024


def call(secrets, name, data, **more):
    token = secrets["TELEGRAM_TOKEN"]
    return request(f"{HOST}/bot{token}/{name}", data, hide=[token], **more)["result"]


def chat(app):
    if not app.get("chat"):
        raise SetupError("config.json: write your channel as \"chat\" under telegram, such as \"@myshop\".")
    return app["chat"]


def check(cfg, app, secrets):
    me = call(secrets, "getMe", {})
    member = call(secrets, "getChatMember", {"chat_id": chat(app), "user_id": me["id"]})
    if not (member["status"] == "administrator" and member.get("can_post_messages")):
        raise SetupError(f"Make the bot @{me['username']} an administrator of {chat(app)} that may post messages.")
    return f"{chat(app)} as @{me['username']}"


def publish(item, cfg, app, secrets):
    text = item["caption"]
    if len(text) > CAPTION_LIMIT:
        text = text[:CAPTION_LIMIT - 1] + "…"
    shots = [("photo", f) for f in item["pictures"]][:9 if item["video"] else 10]
    if item["video"]:
        shots.insert(0, ("video", item["video"]))
    to = {"chat_id": chat(app)}
    if len(shots) == 1:
        sent = [call(secrets, "sendPhoto", {**to, "caption": text}, files={"photo": shots[0][1]}, final=True, timeout=600)]
    else:
        media = [{"type": kind, "media": f"attach://f{i}"} for i, (kind, _) in enumerate(shots)]
        media[0]["caption"] = text
        sent = call(secrets, "sendMediaGroup", {**to, "media": json.dumps(media)},
                    files={f"f{i}": f for i, (_, f) in enumerate(shots)}, final=True, timeout=600)
    name = sent[0].get("chat", {}).get("username")
    return f"https://t.me/{name}/{sent[0]['message_id']}" if name else ""
