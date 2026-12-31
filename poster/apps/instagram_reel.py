"""The video as an Instagram reel, with the poster as its cover."""
from .. import instagram
from ..instagram import ApiError

SECRETS = ("IG_TOKEN",)
NEEDS_VIDEO = True


def client(cfg, secrets):
    return instagram.Instagram(secrets["IG_TOKEN"], cfg["api_version"], cfg["handle"])


def check(cfg, app, secrets):
    ig = client(cfg, secrets)
    ig.can_publish()
    return f"@{ig.account()['username']}"


def publish(item, cfg, app, secrets):
    ig, error = client(cfg, secrets), None
    videos, covers = item["urls"]([item["video"]]), item["urls"]([item["poster"]]) if item["poster"] else None
    for i, (video,) in enumerate(videos):
        try:
            box = ig.create_reel(video, item["caption"], covers[i][0] if covers else "")
            break
        except ApiError as e:
            error = e
    else:
        raise error
    try:
        media_id = ig.publish(box)
    except ApiError as e:
        # The answer can get lost after the reel went out, so ask before anything is repeated.
        try:
            if ig.status(box)[0] == "PUBLISHED":
                return ""
        except ApiError:
            e.maybe_sent = True
        raise e
    try:
        return ig.permalink(media_id)
    except ApiError:
        return ""
