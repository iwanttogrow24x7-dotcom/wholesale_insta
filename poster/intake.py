"""Turns the form "Add a product" (a GitHub issue) into a product folder. The workflow only runs it for the owner's forms."""
import html
import io
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

from . import data, designs
from .repo import push

FIELDS = ("Price", "MOQ", "Delivery", "Delivery note", "Size", "Highlight", "Background", "Hindi name", "Hindi feature")
# Only files that were dropped into the form on GitHub are downloaded.
FILE = re.compile(r"https://github\.com/user-attachments/assets/[0-9a-fA-F-]{36}")
MAX_BYTES = 100_000_000


def parse(body):
    """'### Price\\n\\n151/piece' gives {'price': '151/piece'}."""
    parts = re.split(r"^### +(.+?) *$", body.replace("\r", ""), flags=re.M)
    return {k.strip().lower(): "" if v.strip() == "_No response_" else v.strip() for k, v in zip(parts[1::2], parts[2::2])}


def files_in(text):
    """Returns (address, name) for every file in the text, in order."""
    out = []
    for m in FILE.finditer(text):
        before = text[text.rfind("\n", 0, m.start()) + 1:m.start()]
        after = text[m.end():].split("\n", 1)[0]
        alt = re.search(r"!?\[([^\]]*)\]\($", before) or re.search(r'alt="([^"]*)"[^<]*$', before) or re.match(r'[^>]*alt="([^"]*)"', after)
        if m[0] not in [u for u, _ in out]:
            out.append((m[0], html.unescape(alt[1]) if alt else ""))
    return out


def download(url):
    with urllib.request.urlopen(url, timeout=120) as r:
        body = r.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise data.SetupError("One of the files is larger than 100 MB.")
    return body


def safe(name):
    return " ".join(re.sub(r"[^\w&' -]+", " ", name).split()).strip("-_ ")[:70].strip("-_ ")


def save_photo(body, target):
    """Stores the picture without the place and the phone that photos can carry. Returns False if it is not a picture."""
    from PIL import Image, ImageOps, UnidentifiedImageError
    from pillow_heif import register_heif_opener
    register_heif_opener()
    try:
        with Image.open(io.BytesIO(body)) as im:
            icc = im.info.get("icc_profile")
            im = ImageOps.exif_transpose(im)
            im.thumbnail((2400, 2400))
            clear = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
            im = im.convert("RGBA" if clear else "RGB")
            im.info.clear()
            if clear:
                im.save(target.with_name(target.name + ".png"), icc_profile=icc)
            else:
                im.save(target.with_name(target.name + ".jpg"), quality=95, icc_profile=icc)
    except UnidentifiedImageError:
        return False
    return True


def add(body, get=download):
    """Makes the folder and returns its name."""
    form = parse(body)
    name = safe(form.get("product name", ""))
    if not data.code_of(name):
        raise data.SetupError("The product name needs English letters or numbers.")
    folder = data.ROOT / "products" / name
    if data.code_of(name).lower() in {data.code_of(f.name).lower() for f in folder.parent.iterdir() if f.is_dir()}:
        raise data.SetupError(f"There is already a product called {name}. Choose another name.")
    found = files_in(form.get("photos", ""))
    if not found:
        raise data.SetupError("There is no photo in the form. Edit it, add the photos and save.")
    line = lambda text: " ".join(text.split())
    price = line(form.get("price", ""))
    details = {"Name": line(form["product name"]), "Price": price if "/" in price or not price else f"{price}/piece"}
    details |= {k: line(form.get(k.lower(), "")) for k in FIELDS[1:]}
    folder.mkdir(parents=True)
    try:
        photos, films = 0, 0
        for url, alt in found:
            content = get(url)
            title = safe(alt)
            named = title and (designs.label(Path(title + ".jpg")) or data.split_name(Path(title + ".jpg"))[1])
            stem = title if named and photos else str(photos + 1)
            if not photos:
                colour = data.split_name(Path(title + ".jpg"))[1]
                stem = "main" + (f" - bg {colour}" if colour else "")
            if any(f.stem.lower() == stem.lower() for f in folder.iterdir()):
                stem += f" {photos + 1}"
            if save_photo(content, folder / stem):
                photos += 1
            elif content[4:8] == b"ftyp":
                films += 1
                (folder / f"video{films if films > 1 else ''}.mp4").write_bytes(content)
            else:
                raise data.SetupError("One of the files is not a photo or an MP4 video.")
        (folder / "details.txt").write_text("".join(f"{k}: {v}\n" for k, v in details.items()), "utf-8")
        problems = data.load_product(folder, data.load_config())["problems"]
        if problems:
            raise data.SetupError(" ".join(problems))
    except BaseException:
        for f in folder.iterdir():
            f.unlink()
        folder.rmdir()
        raise
    return name


def main():
    issue = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text("utf-8"))["issue"]
    gh = lambda *a: subprocess.run(["gh", *a, "--repo", os.environ["GITHUB_REPOSITORY"]], check=True)
    number, body = str(issue["number"]), issue.get("body") or ""
    if "### Product name" not in body.replace("\r", ""):
        print("This issue is not a product form.")
        return
    try:
        name = add(body)
    except (data.SetupError, OSError) as e:
        gh("issue", "comment", number, "--body", f"This product was not added. {e}\n\nEdit the form above and save it to try again.")
        print(f"::error::{e}")
        sys.exit(1)
    push(f"Add {name}", "products")
    gh("workflow", "run", "designs.yml")  # a push by a workflow does not start other workflows
    gh("issue", "close", number, "--comment", f"Added **{name}**. In a few minutes its pictures and video are in "
       f"[designs](https://github.com/{os.environ['GITHUB_REPOSITORY']}/tree/HEAD/designs). Nothing is posted before you approve it.")


if __name__ == "__main__":
    main()
