"""Makes the ads for new or changed product folders and records approvals.

python -m poster.designs                 make what is missing
python -m poster.designs approve "Folder name" [version]
python -m poster.designs hold "Folder name" [version]
python -m poster.designs remake "Folder name"      make it again, for example after a change in config.json
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from . import data, plugins, voice
from .cut_out import cut_out, free_memory
from .instagram import ApiError
from .repo import push

ROOT = data.ROOT
DETAIL = re.compile(r"\b(inside|details?|close[\s-]?up)\b", re.I)


def label(photo, folder=""):
    """'Sky blue 2.jpg' gives 'Sky blue' and 'sky blue.jpg' gives 'Sky Blue'. Names given by a camera give nothing."""
    kind = data.shot(photo, folder)
    if kind == "open":
        return "Lid open" if "bottle" in folder.lower() else "Inside"
    name = data.own_name(photo, folder) if folder else data.split_name(photo)[0]
    if kind:
        name = data.SHOT.sub("", name)
    text = re.sub(r"[\s_-]*\(?\d*\)?$", "", name.replace("_", " ")).strip()
    if data.CAMERA_NAME.fullmatch(name) or not text:
        return ""
    return " ".join(w[0].upper() + w[1:] for w in text.split()) if text.islower() else text[0].upper() + text[1:]


def is_detail(photo, folder=""):
    """Photos of the inside or of a detail get a plain slide without price and MOQ."""
    return data.shot(photo, folder) == "open" or bool(DETAIL.search(data.split_name(photo)[0].replace("_", " ")))


def short(text, limit=45):
    """A long highlight stays whole in the caption. The picture has room for its first part only, if that fits."""
    first = re.split(r"[,;]", re.sub(r"\s*\([^)]*\)", "", text))[0].strip()
    return text if len(text) <= limit else first if len(first) <= limit else ""


def words(p, cfg):
    """The texts for this product. Returns them and a list of notes."""
    base = plugins.load("writers", "template").write(p, cfg, {})
    name, notes = cfg["makers"].get("writer", "template"), []
    if name != "template":
        try:
            plugin = plugins.load("writers", name)
            new = plugin.write(p, cfg, plugins.secrets(plugin))
            for key, limit in (("hook", 40), ("intro", 200), ("video_prompt", 1500), ("backdrop_prompt", 1000)):
                text = " ".join(str(new.get(key) or "").split())
                # Prices and amounts come from details.txt only, never from a writer.
                if text and len(text) <= limit and not (key in ("hook", "intro") and re.search(r"[\d₹$%#@]", text)):
                    base[key] = text
        except (ApiError, data.SetupError) as e:
            notes.append(f"The writer {name} did not work, so the fixed texts were used: {e}")
    return base, notes


def own_video(film, target):
    """Turns any video into the format that Instagram and Facebook accept."""
    has_sound = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(film)],
                               capture_output=True, text=True).stdout.strip()
    silence = [] if has_sound else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(film), *silence, "-map", "0:v:0", "-map", "0:a:0" if has_sound else "1:a",
                        "-shortest", "-t", "90", "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                        "pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p", "-c:v", "libx264", "-crf", "21", "-maxrate", "8M", "-bufsize", "16M",
                        "-bf", "0", "-g", "60", "-flags", "+cgop", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "128k", "-use_editlist", "0",
                        "-movflags", "+faststart", str(target)], capture_output=True, text=True)
    if r.returncode:
        raise data.SetupError(f"The video {film.name!r} could not be read.")


def vertical(p, cfg, work, tmp, out):
    """Adds the vertical poster and the video. A problem here never stops the pictures."""
    spec, text, notes = json.loads((work / "product.json").read_text("utf-8")), p["words"], p["notes"]
    spec |= {"hook": text["hook"], "call_to_action": cfg["call_to_action"], "handle": cfg["handle"]}
    if data.size_in_name(p):
        spec["size"] = ""
    maker = cfg["makers"].get("backdrop", "none")
    if maker != "none":
        try:
            plugin = plugins.load("backdrops", maker)
            plugin.make(text["backdrop_prompt"], work / "backdrop.png", cfg, plugins.secrets(plugin))
            from PIL import Image
            with Image.open(work / "backdrop.png") as im:
                im.convert("RGB").save(work / "backdrop.jpg", quality=92)
            spec["backdrop"] = "backdrop.jpg"
        except (ApiError, data.SetupError, OSError) as e:
            notes.append(f"The backdrop maker {maker} did not work, so the plain background was used: {e}")
    (work / "product.json").write_text(json.dumps(spec), "utf-8")

    def poster():
        r = subprocess.run(["node", str(ROOT / "template" / "make_reel.js"), str(work), str(tmp), "poster"], capture_output=True, text=True)
        if r.returncode:
            raise data.SetupError((r.stderr.strip().splitlines() or ["The poster could not be drawn."])[-1])
        shutil.copy(tmp / f"{work.name}-poster.jpg", out / "poster.jpg")

    def video():
        name = cfg["makers"].get("video", "motion")
        if p["own_video"]:
            own_video(p["own_video"], out / "video.mp4")
        elif name != "none":
            parts, plugin = None, plugins.load("videos", name)
            try:
                parts = voice.speak(p, cfg, tmp)
                if parts:
                    voice.make_room(work, parts)
            except (ApiError, data.SetupError, OSError) as e:
                notes.append(f"The video has no voice: {e}")
            film = plugin.make(work, tmp, p, cfg, plugins.secrets(plugin))
            try:
                if parts:
                    voice.add(film, parts, tmp / "with-voice.mp4")
                    film = tmp / "with-voice.mp4"
            except (data.SetupError, OSError) as e:
                notes.append(f"The video has no voice: {e}")
            shutil.copy(film, out / "video.mp4")

    for what, make_it in (("poster", poster), ("video", video)):
        try:
            make_it()
        except (ApiError, data.SetupError, OSError) as e:
            notes.append(f"There is no {what}: {e}")
    (out / "video-prompt.txt").write_text(text["video_prompt"] + "\n", "utf-8")


def draw(p, cfg, out):
    """Runs the ad template. Returns the names of the pictures in posting order."""
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / p["id"]
        work.mkdir()
        spec = {k: p[k] for k in ("name", "price", "unit", "moq", "delivery", "delivery_note", "size", "highlight")}
        spec["highlight"] = short(p["highlight"])
        names = {}
        for i, photo in enumerate(p["photos"]):
            names[photo.name] = f"{i}.png"
            cut_out(photo, work / f"{i}.png")
        free_memory()
        spec["main_image"] = "0.png"
        spec["slides"] = [{"image": names[f.name], "label": label(f, p["folder"].name), "detail": is_detail(f, p["folder"].name)} for f in p["photos"][1:]]
        # Optional hand-made settings for the template, written with the folder's own file names.
        extra = p["folder"] / "design.json"
        if extra.exists():
            spec |= json.loads(extra.read_text("utf-8"))
            spec["main_image"] = names.get(spec["main_image"], spec["main_image"])
            spec["slides"] = [{**s, "image": names.get(s["image"], s["image"])} for s in spec["slides"]]
        if p["theme"]:
            spec["theme"] = p["theme"]
        # A background in a photo's name counts for that picture only.
        own = {names[f]: theme for f, theme in p["themes"].items() if f in names}
        if spec["main_image"] in own:
            spec["main_theme"] = own[spec["main_image"]]
        spec["slides"] = [{**s, "theme": own[s["image"]]} if s["image"] in own else s for s in spec["slides"]]
        (work / "product.json").write_text(json.dumps(spec), "utf-8")
        r = subprocess.run(["node", str(ROOT / "template" / "make_pop_ad.js"), str(work), tmp, "--strict"],
                           capture_output=True, text=True)
        if r.returncode:
            raise data.SetupError((r.stderr.strip().splitlines() or ["The design could not be drawn."])[-1])
        if out.exists():
            shutil.rmtree(out)
        out.mkdir(parents=True)
        files = []
        for i in range(1, len(spec["slides"]) + 2):
            files.append(f"{i}.jpg")
            shutil.copy(Path(tmp) / (p["id"] + (f"-{i}" if i > 1 else "") + ".jpg"), out / files[-1])
        vertical(p, cfg, work, Path(tmp), out)
        return files


def make(cfg):
    """Returns the ids of products that need the owner's help."""
    products, posts, stuck = data.load_products(cfg), data.load_state()["posts"], []
    for p in products:
        if p["id"] in posts:
            continue  # it is out already, or its pictures go out tonight, so the design stays as it was approved
        design, out = data.load_design(p["id"]), ROOT / "designs" / p["id"]
        # Designs from before there were posters and videos get them, unless they are approved already.
        old = "poster" not in design and not design.get("approved")
        if design.get("inputs") == p["inputs"] and design.get("files") and not old:
            continue
        problems = list(p["problems"])
        if not problems:
            try:
                p["words"], p["notes"] = words(p, cfg)
                if p["left_out"]:
                    p["notes"].append(f"Photos that were left out: {', '.join(p['left_out'])}. Desk scenes, close-ups and pictures with text "
                                      f"make no clean ad, and Instagram allows {data.MAX_PHOTOS} pictures.")
                files = draw(p, cfg, out)
                made = lambda f: f if (out / f).exists() else None
                data.save_design(p["id"], {"inputs": p["inputs"], "files": files, "poster": made("poster.jpg"), "video": made("video.mp4"),
                                           "caption": data.caption(p, cfg, p["words"]["intro"]), "notes": p["notes"], "approved": None})
                print(f"{p['folder'].name}: made {len(files)} picture(s), waiting for approval")
                continue
            except (data.SetupError, ValueError, OSError) as e:
                problems = [str(e)]
            except Exception as e:  # a mistake in the code must not stop the other products
                traceback.print_exc()
                problems = [f"The design could not be made ({type(e).__name__}). Ask Claude to look at the log."]
        shutil.rmtree(out, ignore_errors=True)
        data.save_design(p["id"], {"inputs": p["inputs"], "problems": problems})
        print(f"{p['folder'].name}: " + " ".join(problems))
        stuck.append(p["id"])
    known = {p["id"] for p in products}
    for old in (ROOT / "designs").glob("*/design.json"):
        if old.parent.name not in known:
            shutil.rmtree(old.parent)
    return stuck


def decide(cfg, decision, name, version=""):
    """Records approve or hold. A version makes sure that the design is the one the owner saw."""
    products = data.load_products(cfg)
    match = [p for p in products if p["id"].lower() == data.code_of(name).lower()]
    if not match:
        raise data.SetupError(f"There is no product folder called {name!r}. "
                              f"The folders are: {', '.join(p['folder'].name for p in products)}.")
    p = match[0]
    design = data.load_design(p["id"])
    if not design.get("files") or design["inputs"] != p["inputs"] or not p["inputs"].startswith(version):
        raise data.SetupError(f"{p['folder'].name} has no finished design for its current photos and details. "
                              "Look at the new preview first, then approve it.")
    if decision == "remake":
        design = {}
    elif decision == "approve":
        design["approved"] = design["approved"] or datetime.now(timezone.utc).isoformat()
    else:
        design["approved"] = None
    data.save_design(p["id"], design)
    print(f"{decision}: {p['folder'].name}")


def write_page(cfg):
    """designs/README.md shows every design. GitHub displays it when the folder is opened."""
    state, groups = data.load_state(), {"Waiting for your approval": [], "Needs your help": [], "Approved": [], "Posted": []}
    for p in data.load_products(cfg):
        design = data.load_design(p["id"])
        text = f"### {p['folder'].name}\n\n"
        if design.get("problems"):
            groups["Needs your help"].append(text + "\n".join(f"- {x}" for x in design["problems"]) + "\n")
            continue
        text += " ".join(f'<img src="{quote(p["id"])}/{f}" width="260">' for f in design["files"])
        folder = quote(p["id"])
        if design.get("poster"):
            text += f' <img src="{folder}/poster.jpg" width="146">'
        links = [f"[{label}]({folder}/{f})" for label, f in (("Watch the video", design.get("video")), ("Prompt for your own AI video", design.get("video") and "video-prompt.txt")) if f]
        if links:
            text += "\n\n" + " | ".join(links)
        text += "".join(f"\n\n**Note:** {x}" for x in design.get("notes", []))
        text += "\n\n```\n" + design["caption"] + "\n```\n"
        post = state["posts"].get(p["id"], {})
        if post.get("status") == "posted":
            groups["Posted"].append(f"{text}\n[See it on Instagram]({post.get('link')})\n")
        else:
            groups["Approved" if design["approved"] else "Waiting for your approval"].append(text)
    page = "# Designs\n\nMade automatically from the `products` folder. Nothing is posted before you approve it.\n"
    for title, items in groups.items():
        if items:
            page += f"\n## {title}\n\n" + "\n".join(items)
    (ROOT / "designs").mkdir(exist_ok=True)
    (ROOT / "designs" / "README.md").write_text(page, "utf-8")


def main():
    decision, name, version = (*(a.strip() for a in sys.argv[1:4]), "", "", "")[:3]
    try:
        cfg, error = data.load_config(), None
        if name:
            if decision not in ("approve", "hold", "remake"):
                raise data.SetupError("Say approve, hold or remake before the product's name.")
            try:
                decide(cfg, decision, name, version)
            except data.SetupError as e:
                error = e
        stuck = make(cfg)
        write_page(cfg)
        push("Update designs", "designs")
        if error:
            raise error
        if stuck:  # Fails the run, so that GitHub emails the owner.
            raise data.SetupError(f"These products need your help: {', '.join(stuck)}. See the designs folder.")
    except data.SetupError as e:
        print(f"::error::{e}" if os.environ.get("GITHUB_ACTIONS") else f"Stopped: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
