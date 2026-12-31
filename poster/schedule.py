"""Decides what is due. GitHub can start a run late, so a time stays open for a few hours."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


def finished(state, p):
    return state["posts"].get(p["id"], {}).get("status") in ("posted", "failed", "released")


def open_slot(cfg, state, now):
    now = now.astimezone(ZoneInfo(cfg["timezone"]))
    best = None
    for back in (1, 0):
        day = now.date() - timedelta(days=back)
        for t in sorted(cfg["post_times"]):
            slot = datetime.combine(day, datetime.strptime(t, "%H:%M").time(), now.tzinfo)
            if slot <= now <= slot + timedelta(hours=cfg["late_limit_hours"]):
                best = slot
    if best and best.isoformat() not in state["slots"]:
        return best.isoformat()
    return None


def next_job(cfg, products, state, now, force=False):
    """Returns (product, slot) or None. Rows with post_at go first at their own time."""
    left = [p for p in products if not finished(state, p)]
    dated = sorted((p for p in left if p["post_at"] and p["post_at"] <= now), key=lambda p: p["post_at"])
    if dated:
        return dated[0], None
    queue = [p for p in left if not p["post_at"]]
    slot = open_slot(cfg, state, now)
    if queue and (slot or force):
        return queue[0], slot
    return None
