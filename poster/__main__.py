"""Commands: check, run, post-now"""
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from . import data, instagram, schedule
from .repo import push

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
        post["status"] = "failed"
    save(state, f"Could not post {pid}")
    raise error


def post(ig, state, p, slot):
    old = state["posts"].get(p["id"], {})
    files = [ROOT / "designs" / p["id"] / f for f in p["design"]["files"]]
    entry = {"status": "started", "slot": slot, "tries": old.get("tries", 0)}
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


def cmd_run(cfg, force=False):
    now = datetime.now(timezone.utc)
    products, state = data.approved_products(cfg), data.load_state()
    job = schedule.next_job(cfg, products, state, now, force)
    if not cfg["live"]:
        print("Practice mode: nothing was posted. Set \"live\": true in config.json to start.")
        print(f"Would post now: {job[0]['id']} {job[0]['name']}" if job else "Nothing is due now.")
        return
    ig = connect(cfg)
    keep_active(state, now)
    waiting = [k for k, v in state["posts"].items() if v["status"] == "ready"]
    if waiting:
        try:
            publish(ig, state, waiting[0])
        except instagram.ApiError as e:
            # Start over only when Instagram says that this container can never go out.
            if "rejected the media" in str(e):
                state["posts"][waiting[0]]["status"] = "started"
            failed_try(state, waiting[0], e)
    elif job:
        post(ig, state, *job)
    else:
        left = sum(not schedule.finished(state, p) for p in products)
        print(f"Nothing is due now. {left} approved products left.")


def cmd_check(cfg):
    print(f"{len(data.load_products(cfg))} products found, {len(data.approved_products(cfg))} approved.")
    ig = connect(cfg)
    try:
        print(f"Connected to Instagram as @{ig.account()['username']}")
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
    print("The token may publish posts.")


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
