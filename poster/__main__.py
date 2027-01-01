"""Commands: check, run, post-now"""
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from . import data, instagram, plugins, schedule, share
from .repo import git, push

ROOT = data.ROOT
MAX_TRIES = 3
KEEP_ACTIVE_EVERY = timedelta(days=7)


def save(state, message):
    data.save_state(state)
    return push(message, "state.json")


def media_urls(files, sha):
    """Public addresses of the same files on two free hosts, tried in this order."""
    repo = os.environ["GITHUB_REPOSITORY"]
    names = [f.relative_to(ROOT).as_posix() for f in files]
    return [[f"https://raw.githubusercontent.com/{repo}/{sha}/{n}" for n in names],
            [f"https://cdn.jsdelivr.net/gh/{repo}@{sha}/{n}" for n in names]]


def wait_public(urls):
    for url in urls:
        for _ in range(12):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=20):
                    break
            except OSError:
                time.sleep(5)
        else:
            raise instagram.ApiError(f"{url} is not public. Is the repository set to Public?")


def connect(cfg):
    token = os.environ.get("IG_TOKEN", "").strip()
    if not token:
        raise data.SetupError("The IG_TOKEN secret is missing. See step 4 in README.md.")
    return instagram.Instagram(token, cfg["api_version"], cfg["handle"])


def keep_active(state, now):
    """GitHub pauses the schedule of a repo without commits for 60 days, so this makes one a week."""
    last = state.get("active")
    if not last or now - datetime.fromisoformat(last) >= KEEP_ACTIVE_EVERY:
        state["active"] = now.isoformat()
        save(state, "Weekly activity")


def mark_posted(state, pid, media_id, link):
    post = state["posts"][pid]
    if post.get("slot"):
        state["slots"].append(post["slot"])
    state["posts"][pid] = {"status": "posted", "at": datetime.now(timezone.utc).isoformat(),
                           "media_id": media_id, "link": link}
    save(state, f"Posted {pid}")
    print(f"Posted {pid} {link}")


def publish(ig, state, pid):
    """Safe to repeat: a container that is already published is never published again."""
    box = state["posts"][pid]["container"]
    if ig.wait_ready(box) == "PUBLISHED":
        return mark_posted(state, pid, "", "")
    media_id = ig.publish(box)
    try:
        link = ig.permalink(media_id)
    except instagram.ApiError:
        link = ""
    mark_posted(state, pid, media_id, link)


def failed_try(state, pid, error):
    post = state["posts"][pid]
    post["tries"] = post.get("tries", 0) + 1
    post["error"] = str(error)
    if post["tries"] >= MAX_TRIES:
        post.update(status="failed", at=datetime.now(timezone.utc).isoformat())
    save(state, f"Could not post {pid}")
    raise error


def post(ig, state, p, slot):
    old = state["posts"].get(p["id"], {})
    files = [ROOT / "designs" / p["id"] / f for f in p["design"]["files"]]
    entry = {"status": "started", "slot": slot, "tries": old.get("tries", 0),
             **{k: old[k] for k in ("at", "pictures_at") if "pictures_at" in old}}
    state["posts"][p["id"]] = entry
    sha = save(state, f"Prepare {p['id']}")
    try:
        error = None
        for urls in media_urls(files, sha):
            try:
                wait_public(urls)
                entry["container"] = ig.create(urls, p["design"]["caption"], p["name"])
                break
            except instagram.ApiError as e:
                error = e
                print(f"{urls[0].split('/')[2]} did not work: {e}")
        else:
            raise error
        # Saved before publishing, so a crash cannot lead to the same product going out twice.
        entry["status"] = "ready"
        save(state, f"Ready {p['id']}")
        publish(ig, state, p["id"])
    except instagram.ApiError as e:
        failed_try(state, p["id"], e)


def lead(cfg, state, products, job, pictures=None):
    """The scheduled post on Instagram. With Instagram switched off, the product is only released to the other apps."""
    if not plugins.instagram_on(cfg):
        if job:
            if job[1]:
                state["slots"].append(job[1])
            state["posts"][job[0]["id"]] = {"status": "released", "at": datetime.now(timezone.utc).isoformat()}
            save(state, f"Released {job[0]['id']}")
        return
    ig = connect(cfg)
    waiting = [k for k, v in state["posts"].items() if v["status"] == "ready"]
    if waiting:
        try:
            publish(ig, state, waiting[0])
        except instagram.ApiError as e:
            # Start over only when Instagram says that this container can never go out.
            if "rejected the media" in str(e):
                state["posts"][waiting[0]]["status"] = "started"
            failed_try(state, waiting[0], e)
    elif pictures:
        post(ig, state, pictures, None)
    elif job and plugins.video_first(cfg):
        now = datetime.now(timezone.utc)
        if job[1]:
            state["slots"].append(job[1])
        # share.follow sends the video in this same run.
        state["posts"][job[0]["id"]] = {"status": "waiting", "at": now.isoformat(),
                                        "pictures_at": schedule.pictures_time_after(cfg, now).isoformat()}
        save(state, f"Video first: {job[0]['id']}")
        print(f"{job[0]['id']}: the video goes now, the pictures at {cfg['pictures_time']}")
    elif job:
        post(ig, state, *job)
    else:
        left = sum(not schedule.finished(state, p) for p in products)
        print(f"Nothing is due now. {left} approved products left.")


def make_item(p):
    """What every app plug-in receives. urls() gives the public addresses of files, one list per free host."""
    folder, design = ROOT / "designs" / p["id"], p["design"]
    path = lambda name: folder / name if name else None
    sha = git("rev-parse", "HEAD")
    def urls(files):
        out = media_urls(files, sha)
        wait_public(out[0])
        return out
    return {"id": p["id"], "name": p["name"], "caption": design["caption"], "price": p["price"], "unit": p["unit"], "moq": p["moq"],
            "pictures": [folder / f for f in design["files"]], "poster": path(design.get("poster")),
            "video": path(design.get("video")), "urls": urls}


def cmd_run(cfg, force=False):
    now = datetime.now(timezone.utc)
    products, state = data.approved_products(cfg), data.load_state()
    pictures = schedule.next_pictures(cfg, products, state, now, force)
    job = None if pictures else schedule.next_job(cfg, products, state, now, force)
    if not cfg["live"]:
        print("Practice mode: nothing was posted. Set \"live\": true in config.json to start.")
        p = pictures or job and job[0]
        print(f"Would post now: {p['id']} {p['name']}" if p else "Nothing is due now.")
        return
    problems = []
    try:
        keep_active(state, now)
        lead(cfg, state, products, job, pictures)
    except instagram.ApiError as e:
        problems.append(f"instagram: {e}")
    problems += share.follow(cfg, state, products, save, make_item)
    if problems:
        raise instagram.ApiError(" | ".join(problems))


def check_instagram(cfg):
    ig = connect(cfg)
    try:
        name = ig.account()["username"]
        ig.can_publish()
    except instagram.ApiError:
        # Shows whether Meta refuses everything or only the Instagram part. The log is public, so no ids.
        for what, path in (("system user", "me"), ("app", "app"), ("permissions", "me/permissions")):
            try:
                ig.call("GET", f"{ig.base}/{path}")
                print(f"Meta answers for the {what}.")
            except instagram.ApiError as e:
                print(f"Meta refuses the {what}: {e}")
        raise
    return f"@{name}"


def cmd_check(cfg):
    print(f"{len(data.load_products(cfg))} products found, {len(data.approved_products(cfg))} approved.")
    checks = {"instagram": lambda: check_instagram(cfg)} if plugins.instagram_on(cfg) else {}
    def ask(name, app):
        plugin = plugins.load("apps", name)
        return plugin.check(cfg, app, plugins.secrets(plugin))
    checks |= {name: lambda n=name, a=app: ask(n, a) for name, app in plugins.apps_on(cfg).items()}
    problems = []
    for name, test in checks.items():
        try:
            print(f"{name}: ready, {test()}")
        except (instagram.ApiError, data.SetupError) as e:
            problems.append(f"{name}: {e}")
            print(f"{name}: NOT ready. {e}")
    print("Switched off: " + (", ".join(n for n, a in cfg["apps"].items() if not a.get("on")) or "nothing"))
    if problems:
        raise instagram.ApiError(" | ".join(problems))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    try:
        cfg = data.load_config()
        {"run": cmd_run, "post-now": lambda c: cmd_run(c, True), "check": cmd_check}[cmd](cfg)
    except (data.SetupError, instagram.ApiError) as e:
        print(f"::error::{e}" if os.environ.get("GITHUB_ACTIONS") else f"Stopped: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
