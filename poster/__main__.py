"""Commands: preview, check, run, post-now"""
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from . import data, instagram, render, schedule

ROOT = data.ROOT
MAX_TRIES = 3
CHECK_TOKEN_EVERY = timedelta(days=7)
WARN_BEFORE = timedelta(days=14)


def git(*args):
    who = ["-c", "user.name=autoposter", "-c", "user.email=autoposter@users.noreply.github.com"]
    return subprocess.run(["git", *who, *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def push(message):
    """Saves media and state to the repo and returns the commit id."""
    git("add", "-A", "state.json", *(["media"] if (ROOT / "media").exists() or git("ls-files", "media") else []))
    if git("diff", "--cached", "--name-only"):
        git("commit", "-m", message)
        git("pull", "--rebase", "--autostash", "-q")
        git("push", "-q")
    return git("rev-parse", "HEAD")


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


def check_token(ig, state, now):
    """Once a week. Returns a warning if the token ends soon.
    The weekly commit also keeps the repo active, so GitHub does not pause the schedule."""
    last = state["token"].get("checked")
    if last and now - datetime.fromisoformat(last) < CHECK_TOKEN_EVERY:
        return None
    state["token"] = {"checked": now.isoformat()}
    data.save_state(state)
    push("Weekly token check")
    try:
        end = ig.expires()
    except (instagram.ApiError, KeyError) as e:
        print(f"Could not read when the token ends: {e}")
        return None
    if end and end - now < WARN_BEFORE:
        return f"The Instagram token stops working on {end:%d %B %Y}. Generate a new one and update IG_TOKEN."
    return None


def mark_posted(state, pid, media_id, link):
    post = state["posts"][pid]
    if post.get("slot"):
        state["slots"].append(post["slot"])
    for name in post.get("files", []):
        (ROOT / name).unlink(missing_ok=True)
    state["posts"][pid] = {"status": "posted", "at": datetime.now(timezone.utc).isoformat(),
                           "media_id": media_id, "link": link}
    data.save_state(state)
    push(f"Posted {pid}")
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
    data.save_state(state)
    push(f"Could not post {pid}")
    raise error


def post(ig, cfg, state, p, slot):
    old = state["posts"].get(p["id"], {})
    kind, files = render.render(p, cfg, ROOT / "media")
    entry = {"status": "started", "slot": slot, "tries": old.get("tries", 0),
             "files": [f.relative_to(ROOT).as_posix() for f in files]}
    state["posts"][p["id"]] = entry
    data.save_state(state)
    sha = push(f"Prepare {p['id']}")
    try:
        error = None
        for urls in media_urls(files, sha):
            try:
                wait_public(urls)
                entry["container"] = ig.create(kind, urls, data.caption(p, cfg), p["name"])
                break
            except instagram.ApiError as e:
                error = e
                print(f"{urls[0].split('/')[2]} did not work: {e}")
        else:
            raise error
        # Saved before publishing, so a crash cannot lead to the same product going out twice.
        entry["status"] = "ready"
        data.save_state(state)
        push(f"Ready {p['id']}")
        publish(ig, state, p["id"])
    except instagram.ApiError as e:
        failed_try(state, p["id"], e)


def cmd_run(cfg, force=False):
    now = datetime.now(timezone.utc)
    products, state = data.load_products(cfg), data.load_state()
    job = schedule.next_job(cfg, products, state, now, force)
    if not cfg["live"]:
        print("Practice mode: nothing was posted. Set \"live\": true in config.json to start.")
        print(f"Would post now: {job[0]['id']} {job[0]['name']}" if job else "Nothing is due now.")
        return
    samples = [p["id"] for p in products if p["id"].upper().startswith("SAMPLE")]
    if samples or cfg["handle"] == "@yourhandle":
        raise data.SetupError("Replace the sample products and @yourhandle before going live.")
    ig = connect(cfg)
    warning = check_token(ig, state, now)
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
        post(ig, cfg, state, *job)
    else:
        left = sum(not schedule.finished(state, p) for p in products)
        print(f"Nothing is due now. {left} products left in the list.")
    if warning:  # Fails the run, so that GitHub emails the owner.
        raise instagram.ApiError(warning)


def cmd_check(cfg):
    print(f"{len(data.load_products(cfg))} products read, no mistakes found.")
    ig = connect(cfg)
    print(f"Connected to Instagram as @{ig.account()['username']}")
    try:
        end = ig.expires()
        print(f"The token works until {end:%d %B %Y}." if end else "The token does not expire.")
    except (instagram.ApiError, KeyError) as e:
        print(f"Could not read when the token ends: {e}")


def cmd_preview(cfg):
    for p in data.load_products(cfg):
        kind, files = render.render(p, cfg, ROOT / "previews")
        (ROOT / "previews" / f"{p['id']}-caption.txt").write_text(data.caption(p, cfg), "utf-8")
        print(f"{p['id']}: {kind}, {len(files)} file(s)")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "preview"
    try:
        cfg = data.load_config()
        {"run": cmd_run, "post-now": lambda c: cmd_run(c, True),
         "check": cmd_check, "preview": cmd_preview}[cmd](cfg)
    except (data.SetupError, instagram.ApiError) as e:
        print(f"::error::{e}" if os.environ.get("GITHUB_ACTIONS") else f"Stopped: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
