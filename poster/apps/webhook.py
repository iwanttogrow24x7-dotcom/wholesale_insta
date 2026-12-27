"""Sends the finished post as JSON to one address, for n8n, Make, Zapier or your own program.

The address is a secret, because anyone who knows it can send posts to it.
"""
from ..data import SetupError
from ..web import request

SECRETS = ("WEBHOOK_URL",)


def address(secrets):
    if not secrets["WEBHOOK_URL"].startswith("https://"):
        raise SetupError("The secret WEBHOOK_URL must start with https://.")
    return secrets["WEBHOOK_URL"]


def check(cfg, app, secrets):
    address(secrets)
    return "address is set (nothing was sent)"


def publish(item, cfg, app, secrets):
    first = lambda files: item["urls"](files)[0]
    request(address(secrets), {
        "id": item["id"], "name": item["name"], "caption": item["caption"], "price": item["price"], "unit": item["unit"],
        "moq": item["moq"], "pictures": first(item["pictures"]),
        "poster": first([item["poster"]])[0] if item["poster"] else None,
        "video": first([item["video"]])[0] if item["video"] else None,
    }, as_json=True, final=True, hide=[secrets["WEBHOOK_URL"]])
    return ""
