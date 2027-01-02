"""Decides what is due. GitHub can start a run late, so a time stays open for a few hours."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


def finished(state, p):
    return state["posts"].get(p["id"], {}).get("status") in ("posted", "failed", "released")


def latest(cfg, times, now):
    """The last of these times that is still open, or None."""
    now = now.astimezone(ZoneInfo(cfg["timezone"]))
    best = None
    for back in (1, 0):
        day = now.date() - timedelta(days=back)
        for t in sorted(times):
            slot = datetime.combine(day, datetime.strptime(t, "%H:%M").time(), now.tzinfo)
            if slot <= now <= slot + timedelta(hours=cfg["late_limit_hours"]):
                best = slot
    return best


def open_slot(cfg, state, now):
    best = latest(cfg, cfg["post_times"], now)
    if best and best.isoformat() not in state["slots"]:
        return best.isoformat()
    return None


def video_first(state, p):
    """True from the moment the video went out until the pictures are out too."""
    return "pictures_at" in state["posts"].get(p["id"], {}) and not finished(state, p)


def pictures_time_after(cfg, now):
    now = now.astimezone(ZoneInfo(cfg["timezone"]))
    at = datetime.combine(now.date(), datetime.strptime(cfg["pictures_time"], "%H:%M").time(), now.tzinfo)
    return at if at > now else at + timedelta(days=1)


def next_pictures(cfg, products, state, now, force=False):
    """The product whose video is out and whose pictures are due, or None."""
    left = sorted((p for p in products if video_first(state, p)), key=lambda p: state["posts"][p["id"]]["pictures_at"])
    if not left or force:
        return left[0] if left else None
    slot = latest(cfg, [cfg["pictures_time"]], now) if cfg.get("pictures_time") else now
    return left[0] if slot and datetime.fromisoformat(state["posts"][left[0]["id"]]["pictures_at"]) <= slot else None


def next_job(cfg, products, state, now, force=False):
    """Returns (product, slot) or None. Rows with post_at go first at their own time."""
    left = [p for p in products if not finished(state, p) and not video_first(state, p)]
    dated = sorted((p for p in left if p["post_at"] and p["post_at"] <= now), key=lambda p: p["post_at"])
    if dated:
        return dated[0], None
    queue = [p for p in left if not p["post_at"]]
    slot = open_slot(cfg, state, now)
    if queue and (slot or force):
        return queue[0], slot
    return None
