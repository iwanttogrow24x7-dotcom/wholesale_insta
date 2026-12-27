"""An empty studio scene from Google's Gemini image model. Google has no free level for this one: every picture costs money."""
import base64

from ..instagram import ApiError
from ..web import request

SECRETS = ("GEMINI_KEY",)
HOST = "https://generativelanguage.googleapis.com"


def make(prompt, out, cfg, secrets):
    model = cfg["makers"].get("gemini_image_model", "gemini-2.5-flash-image")
    r = request(f"{HOST}/v1beta/models/{model}:generateContent", {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "4:5"}},
    }, as_json=True, headers={"x-goog-api-key": secrets["GEMINI_KEY"]}, hide=[secrets["GEMINI_KEY"]])
    try:
        parts = r["candidates"][0]["content"]["parts"]
        out.write_bytes(base64.b64decode(next(x["inlineData"]["data"] for x in parts if "inlineData" in x)))
    except (KeyError, IndexError, TypeError, ValueError, StopIteration):
        raise ApiError("Gemini gave no picture.") from None
