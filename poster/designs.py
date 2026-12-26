"""Makes the ads for new or changed product folders and records approvals.

python -m poster.designs                 make what is missing
python -m poster.designs "Folder name"   approve that product's current design
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from . import data
from .repo import push

ROOT = data.ROOT
CAMERA_NAME = re.compile(r"(img|dsc|dcim|pxl|photo|image|picture|screenshot|whatsapp|main|untitled)?[\W\d_]*$|"
                         r"(img|dsc|pxl|screenshot|whatsapp|chatgpt|gemini)[\W_].*", re.I)


def label(photo):
    """'Sky blue 2.jpg' gives 'Sky blue'. Names given by a camera give nothing."""
    text = re.sub(r"[\s_-]*\(?\d*\)?$", "", photo.stem.replace("_", " ")).strip()
    if CAMERA_NAME.fullmatch(photo.stem) or not text:
        return ""
    return text[0].upper() + text[1:]


def cut_out(photo, target):
    """Removes the background, unless the picture has none, and crops to the product."""
    from PIL import Image, ImageOps
    from pillow_heif import register_heif_opener
    register_heif_opener()
    with Image.open(photo) as im:
        im = ImageOps.exif_transpose(im)
        im.thumbnail((2400, 2400))
        rgba = im.convert("RGBA")
    if rgba.getchannel("A").getextrema()[0] > 20:
        from rembg import new_session, remove
        cut_out.session = getattr(cut_out, "session", None) or new_session("isnet-general-use")
        rgba = remove(rgba.convert("RGB"), session=cut_out.session)
        # Bits of the old background are faint or lie apart from the product.
        import numpy as np
        from scipy import ndimage
        alpha = np.asarray(rgba.getchannel("A"))
        parts, count = ndimage.label(alpha > 128)
        if count:
            sizes = np.bincount(parts.ravel())[1:]
            big = np.isin(parts, np.flatnonzero(sizes >= 0.01 * sizes.max()) + 1)
            near = ndimage.binary_dilation(big, iterations=6)
            rgba.putalpha(Image.fromarray(np.where(near, alpha, 0).astype("uint8")))
    solid = rgba.getchannel("A").point(lambda a: 255 if a > 20 else 0)
    if solid.histogram()[255] < 0.02 * rgba.width * rgba.height:
        raise data.SetupError(f"No product could be found in the photo {photo.name}. Try a plainer background.")
    rgba.crop(solid.getbbox()).save(target)


def draw(p, cfg, out):
    """Runs the ad template. Returns the names of the pictures in posting order."""
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / p["id"]
        work.mkdir()
        spec = {k: p[k] for k in ("name", "price", "unit", "moq", "delivery", "delivery_note", "size", "highlight")}
        names = {}
        for i, photo in enumerate(p["photos"]):
            names[photo.name] = f"{i}.png"
            cut_out(photo, work / f"{i}.png")
        spec["main_image"] = "0.png"
        spec["slides"] = [{"image": names[f.name], "label": label(f)} for f in p["photos"][1:]]
        # Optional hand-made settings for the template, written with the folder's own file names.
        extra = p["folder"] / "design.json"
        if extra.exists():
            spec |= json.loads(extra.read_text("utf-8"))
            spec["main_image"] = names.get(spec["main_image"], spec["main_image"])
            spec["slides"] = [{**s, "image": names.get(s["image"], s["image"])} for s in spec["slides"]]
        if p["theme"]:
            spec["theme"] = p["theme"]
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
        return files


def make(cfg):
    """Returns the ids of products that need the owner's help."""
    products, stuck = data.load_products(cfg), []
    for p in products:
        design, out = data.load_design(p["id"]), ROOT / "designs" / p["id"]
        if design.get("inputs") == p["inputs"] and design.get("files"):
            continue
        problems = list(p["problems"])
        if not problems:
            try:
                files = draw(p, cfg, out)
                data.save_design(p["id"], {"inputs": p["inputs"], "files": files,
                                           "caption": data.caption(p, cfg), "approved": None})
                print(f"{p['folder'].name}: made {len(files)} picture(s), waiting for approval")
                continue
            except (data.SetupError, ValueError, OSError) as e:
                problems = [str(e)]
        shutil.rmtree(out, ignore_errors=True)
        data.save_design(p["id"], {"inputs": p["inputs"], "problems": problems})
        print(f"{p['folder'].name}: " + " ".join(problems))
        stuck.append(p["id"])
    known = {p["id"] for p in products}
    for old in (ROOT / "designs").glob("*/design.json"):
        if old.parent.name not in known:
            shutil.rmtree(old.parent)
    return stuck


def approve(cfg, name):
    products = data.load_products(cfg)
    match = [p for p in products if p["id"].lower() == data.code_of(name).lower()]
    if not match:
        raise data.SetupError(f"There is no product folder called {name!r}. "
                              f"The folders are: {', '.join(p['folder'].name for p in products)}.")
    p = match[0]
    design = data.load_design(p["id"])
    if not design.get("files") or design["inputs"] != p["inputs"]:
        raise data.SetupError(f"{p['folder'].name} has no finished design for its current photos and details. "
                              "Look at the new preview first, then approve it.")
    design["approved"] = design["approved"] or datetime.now(timezone.utc).isoformat()
    data.save_design(p["id"], design)
    print(f"Approved {p['folder'].name}")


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
    name = " ".join(sys.argv[1:]).strip()
    try:
        cfg, error = data.load_config(), None
        if name:
            try:
                approve(cfg, name)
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
