"""The video as a reel on a Facebook Page. Settings are the same as for facebook."""
import time

from ..instagram import ApiError
from ..web import request
from . import facebook

SECRETS = facebook.SECRETS
NEEDS_VIDEO = True
UPLOAD = "https://rupload.facebook.com"
check = facebook.check


def publish(item, cfg, app, secrets, wait=time.sleep):
    p = facebook.page(cfg, app, secrets)
    base, token = f"{facebook.HOST}/{cfg['api_version']}", p["access_token"]
    reels = f"{base}/{p['id']}/video_reels"
    video = request(reels, {"upload_phase": "start", "access_token": token}, hide=[token])["video_id"]
    film = item["video"].read_bytes()
    request(f"{UPLOAD}/video-upload/{cfg['api_version']}/{video}", film, hide=[token], timeout=600,
            headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(film)),
                     "Content-Type": "application/octet-stream"})
    request(reels, {"upload_phase": "finish", "video_id": video, "video_state": "PUBLISHED",
                    "description": item["caption"], "access_token": token}, hide=[token], final=True)
    link = f"https://www.facebook.com/reel/{video}"
    # Facebook accepts first and checks the video afterwards.
    for pause in (10, 20, 30, 60, 60, 60):
        try:
            state = request(f"{base}/{video}?fields=status", headers={"Authorization": f"Bearer {token}"}, hide=[token])["status"]
        except (ApiError, KeyError):
            break
        if state.get("video_status") == "error":
            raise ApiError(f"Facebook refused the video: {str(state)[:300]}")
        if state.get("video_status") == "ready":
            break
        wait(pause)
    return link
