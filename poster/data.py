"""Reads config.json, state.json, the product folders and their designs."""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
PHOTO_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif")
MAX_PHOTOS = 10  # Instagram's limit for one post
NAMES = {"minimum order": "moq", "post on": "post at", "colour": "background", "background colour": "background"}

THEMES = ("blue", "lilac", "yellow", "peach", "mint")  # the backgrounds in template/make_pop_ad.js
BG = re.compile(r"[\s_-]*(?<![^\W\d_])bg[\s_-]*([^\W\d_]*)", re.I)


class SetupError(Exception):
    """A mistake in the files that the owner can fix."""


def load_config():
    try:
        cfg = json.loads((ROOT / "config.json").read_text("utf-8"))
    except json.JSONDecodeError as e:
        raise SetupError(f"config.json has a typo on line {e.lineno}: {e.msg}")
    for t in cfg["post_times"]:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
            raise SetupError(f"config.json: post time {t!r} must look like 09:30")
    return cfg


def code_of(name):
    return re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-")


def read_details(folder):
    """Returns the 'Key: value' lines of the folder's text file, and a problem or None."""
    texts = [f for f in folder.iterdir() if f.suffix.lower() == ".txt" and not f.name.startswith(".")]
    if any(f.suffix.lower() in (".rtf", ".doc", ".docx") for f in folder.iterdir()):
        return {}, "The details must be a plain text file. Copy details.txt from the folder \"_COPY ME\"."
    if len(texts) != 1:
        return {}, "The folder needs one details.txt file." if not texts else "The folder has more than one text file."
    raw = texts[0].read_bytes()
    if raw.startswith(b"{\\rtf"):
        return {}, "details.txt was saved as rich text. Copy details.txt from the folder \"_COPY ME\"."
    text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "replace")
    out = {}
    for line in text.splitlines():
        key, colon, value = line.replace("：", ":").partition(":")
        key = " ".join(key.lower().split())
        if colon and value.strip():
            out[NAMES.get(key, key)] = value.strip()
    return out, None


def split_name(photo):
    """'Hello Kitty - bg mint.png' gives ('Hello Kitty', 'mint'). Without bg the second part is None."""
    m = BG.search(photo.stem)
    if not m:
        return photo.stem, None
    return (photo.stem[:m.start()] + photo.stem[m.end():]).strip(), m[1].lower()


def theme_of(colour):
    return "lilac" if colour == "purple" else colour


def natural(name):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", name.lower())]


def load_product(folder, cfg):
    d, problem = read_details(folder)
    problems = [problem] if problem else []
    price, _, unit = d.get("price", "").partition("/")
    number = re.search(r"\d[\d,]*(\.\d+)?", price)
    unit = (d.get("unit") or unit).strip()
    unit = re.sub(r"^per\s+", "", unit, flags=re.I)
    moq = d.get("moq", "")
    if moq.isdigit() and unit.lower() == "piece":
        moq += " piece" if moq == "1" else " pieces"
    p = {"id": code_of(folder.name), "folder": folder, "name": d.get("name") or folder.name,
         "price": number.group() if number else "", "unit": f"per {unit}" if unit else "", "moq": moq,
         "delivery": d.get("delivery", ""), "delivery_note": d.get("delivery note", ""),
         "size": d.get("size", ""), "highlight": d.get("highlight", ""),
         "theme": theme_of(d.get("background", "").lower()), "post_at": None}
    if not problem:
        missing = [label for key, label in (("price", "Price"), ("unit", "the unit after the price, such as 192/piece"),
                                            ("moq", "MOQ"), ("delivery", "Delivery")) if not p[key]]
        if missing:
            problems.append("details.txt is missing: " + ", ".join(missing) + ".")
    if d.get("post at"):
        try:
            p["post_at"] = datetime.strptime(d["post at"], "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(cfg["timezone"]))
        except ValueError:
            problems.append("\"Post at\" must look like 2027-01-31 18:30.")
    # The photo called "main" leads the post. The others follow by name.
    p["photos"] = sorted((f for f in folder.iterdir()
                          if f.suffix.lower() in PHOTO_TYPES and not f.name.startswith(".")),
                         key=lambda f: (not f.stem.lower().startswith("main"), natural(split_name(f)[0]), f.name))
    choices = "Use one of: " + ", ".join(THEMES) + "."
    if p["theme"] not in ("", "auto", *THEMES):
        problems.append(f"Background {p['theme']!r} in details.txt is not available. {choices}")
    p["themes"] = {}
    for f in p["photos"]:
        colour = split_name(f)[1]
        if colour is None:
            continue
        p["themes"][f.name] = theme_of(colour)
        if not colour:
            problems.append(f"The photo name {f.name!r} has no colour after bg. {choices}")
        elif p["themes"][f.name] not in THEMES:
            problems.append(f"The background {colour!r} in the photo name {f.name!r} is not available. {choices}")
    if not p["photos"]:
        problems.append("The folder has no photos.")
    if len(p["photos"]) > MAX_PHOTOS:
        problems.append(f"Instagram allows {MAX_PHOTOS} pictures in one post, and this folder has {len(p['photos'])}.")
    p["problems"] = problems
    h = hashlib.sha256()
    for f in sorted(folder.iterdir()):
        if f.is_file() and not f.name.startswith("."):
            h.update(f.name.encode() + b"\0" + hashlib.sha256(f.read_bytes()).digest())
    p["inputs"] = h.hexdigest()
    return p


def load_products(cfg):
    """One product per folder in products/. Folders that start with _ are ignored."""
    base = ROOT / "products"
    folders = sorted((f for f in base.iterdir() if f.is_dir() and f.name[0] not in "._"),
                     key=lambda f: natural(f.name)) if base.exists() else []
    out, seen = [], {}
    for folder in folders:
        p = load_product(folder, cfg)
        if not p["id"]:
            raise SetupError(f"The folder name {folder.name!r} needs English letters or numbers.")
        if p["id"].lower() in seen:
            raise SetupError(f"The folders {seen[p['id'].lower()]!r} and {folder.name!r} are too alike. Rename one.")
        seen[p["id"].lower()] = folder.name
        out.append(p)
    return out


def caption(p, cfg):
    lines = [" ".join(x for x in (p["name"], p["size"]) if x), "",
             f"Price: {cfg['currency']}{p['price']} {p['unit']}", f"Minimum order: {p['moq']}"]
    if p["highlight"]:
        lines.append(p["highlight"])
    lines.append(". ".join(x.rstrip(".") for x in (p["delivery"], p["delivery_note"]) if x))
    tags = " ".join("#" + t.lstrip("#") for t in cfg["hashtags"][:30])
    tail = f"\n\n{cfg['call_to_action']} {cfg['handle']}\n\n{tags}".rstrip()
    return "\n".join(lines)[:2200 - len(tail)] + tail


def load_design(pid):
    f = ROOT / "designs" / pid / "design.json"
    return json.loads(f.read_text("utf-8")) if f.exists() else {}


def save_design(pid, design):
    f = ROOT / "designs" / pid / "design.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(design, indent=2, ensure_ascii=False) + "\n", "utf-8")


def approved_products(cfg):
    """Products whose approved design still matches the folder, oldest approval first."""
    out = []
    for p in load_products(cfg):
        design = load_design(p["id"])
        if not p["problems"] and design.get("approved") and design.get("inputs") == p["inputs"]:
            out.append({**p, "design": design})
    return sorted(out, key=lambda p: p["design"]["approved"])


def load_state():
    f = ROOT / "state.json"
    s = json.loads(f.read_text("utf-8")) if f.exists() else {}
    s.setdefault("posts", {})
    s.setdefault("slots", [])
    return s


def save_state(s):
    s["slots"] = s["slots"][-60:]
    (ROOT / "state.json").write_text(json.dumps(s, indent=2, ensure_ascii=False) + "\n", "utf-8")
