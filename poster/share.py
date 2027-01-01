"""Takes a product that just went out to the other apps that are switched on, once per app.

With "pictures_time" in config.json, apps that need the video come first and the others wait for the pictures."""
from datetime import datetime, timedelta, timezone

from . import data, plugins, schedule
from .instagram import ApiError

MAX_TRIES = 3
WINDOW = timedelta(hours=48)  # an app that is switched on later does not receive old products
DONE = ("posted", "failed", "unsure", "skipped")


def needs_video(name):
    try:
        return getattr(plugins.load("apps", name), "NEEDS_VIDEO", False)
    except data.SetupError:
        return True  # follow() explains what is wrong


def due(cfg, state, products, now):
    out = []
    for p in products:
        lead = state["posts"].get(p["id"], {})
        waiting = schedule.video_first(state, p)
        if not (waiting or schedule.finished(state, p)) or not lead.get("at"):
            continue
        if now - datetime.fromisoformat(lead["at"]) > WINDOW:
            continue
        for name, app in plugins.apps_on(cfg).items():
            if waiting and not needs_video(name):
                continue
            if state["apps"].get(name, {}).get(p["id"], {}).get("status") not in DONE:
                out.append((p, name, app))
    return out


def follow(cfg, state, products, save, make_item, now=None):
    """Returns a list of problems. One app that fails does not stop the others."""
    now, problems = now or datetime.now(timezone.utc), []
    for p, name, app in due(cfg, state, products, now):
        seen = state["apps"].setdefault(name, {})
        entry = seen.setdefault(p["id"], {"tries": 0})

        def finish(status, **more):
            entry.update(status=status, at=datetime.now(timezone.utc).isoformat(), **more)
            save(state, f"{name}: {status} {p['id']}")

        if entry.get("status") == "sending":
            # An earlier run stopped in the middle, so nobody knows if the post is out. Never post twice.
            finish("unsure")
            problems.append(f"{name}: a run stopped while posting {p['name']}. Look there, and post it by hand if it is missing.")
            continue
        try:
            plugin = plugins.load("apps", name)
            keys = plugins.secrets(plugin)
        except data.SetupError as e:
            del seen[p["id"]]
            problems.append(f"{name}: {e}")
            continue
        item = make_item(p)
        if getattr(plugin, "NEEDS_VIDEO", False) and not item["video"]:
            finish("skipped")
            print(f"{name}: skipped {p['id']}, it has no video")
            continue
        entry["status"] = "sending"
        save(state, f"{name}: sending {p['id']}")
        try:
            link = plugin.publish(item, cfg, app, keys)
        except (ApiError, data.SetupError) as e:
            entry["tries"] += 1
            unsure = getattr(e, "maybe_sent", False)
            finish("unsure" if unsure else "failed" if entry["tries"] >= MAX_TRIES else "retry", error=str(e))
            problems.append(f"{name}: {e}" + (" The post may be out already, so it is not repeated. Look there." if unsure else ""))
            continue
        finish("posted", link=link or "")
        print(f"{name}: posted {p['id']} {link or ''}")
    return problems
