"""An empty studio scene from Cloudflare Workers AI, which has a free amount per day."""
import base64

from ..instagram import ApiError
from ..web import request

SECRETS = ("CLOUDFLARE_ACCOUNT", "CLOUDFLARE_TOKEN")
HOST = "https://api.cloudflare.com"
MODEL = "@cf/black-forest-labs/flux-2-klein-4b"


def make(prompt, out, cfg, secrets):
    r = request(f"{HOST}/client/v4/accounts/{secrets['CLOUDFLARE_ACCOUNT']}/ai/run/{MODEL}",
                {"prompt": prompt, "width": 832, "height": 1072}, as_json="multipart",
                headers={"Authorization": f"Bearer {secrets['CLOUDFLARE_TOKEN']}"}, hide=list(secrets.values()))
    try:
        out.write_bytes(base64.b64decode(r["result"]["image"]))
    except (KeyError, TypeError, ValueError):
        raise ApiError("Cloudflare gave no picture.") from None
