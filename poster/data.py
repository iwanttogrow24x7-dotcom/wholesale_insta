"""Reads config.json, state.json, the product folders and their designs."""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
PHOTO_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif")
VIDEO_TYPES = (".mp4", ".mov")
MAX_PHOTOS = 10  # Instagram's limit for one post
NAMES = {"minimum order": "moq", "post on": "post at", "colour": "background", "background colour": "background"}

THEMES = ("blue", "lilac", "yellow", "peach", "mint", "pink")  # tuned by hand in template/make_pop_ad.js
SAME = {"purple": "lilac", "light purple": "lilac", "light blue": "blue", "light yellow": "yellow", "light pink": "pink"}
# Everyday names that the web's own list of colours does not have.
COLOURS = {"apricot": "#fbceb1", "baby pink": "#f4c2c2", "brown": "#8b5a2b", "burgundy": "#800020", "champagne": "#f7e7ce", "charcoal": "#555555",
           "coffee": "#6f4e37", "copper": "#b87333", "cream": "#fff1c9", "golden": "#ffd700", "gray": "#808080",
           "lemon": "#fff44f", "mauve": "#c79bd2", "mustard": "#e1ad01", "nude": "#e3bc9a", "off white": "#f5f1e6",
           "rose": "#ff66a3", "sea blue": "#2e8bc0", "sky": "#87ceeb", "wine": "#722f37"}
SHADE = re.compile(r"^(very|light|pale|pastel|soft|baby|bright|hot|deep|dark|medium) ")
BG = re.compile(r"[\s_-]*(?<![^\W\d_])bg[\s_-]*((?:[^\W\d_]+(?:[\s_-]+[^\W\d_]+)*)?)", re.I)

# Names given by a camera or an app, which say nothing about the product.
CAMERA_NAME = re.compile(r"(img|dsc|dcim|pxl|photo|image|picture|screenshot|whatsapp|main|untitled)?[\W\d_]*$|"
                         r"(img|dsc|pxl|screenshot|whatsapp|chatgpt|gemini)[\W_].*", re.I)


class SetupError(Exception):
    """A mistake in the files that the owner can fix."""


def load_config():
    try:
        cfg = json.loads((ROOT / "config.json").read_text("utf-8"))
    except json.JSONDecodeError as e:
        raise SetupError(f"config.json has a typo on line {e.lineno}: {e.msg}")
    for t in cfg["post_times"] + ([cfg["pictures_time"]] if cfg.get("pictures_time") else []):
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
            raise SetupError(f"config.json: post time {t!r} must look like 09:30")
    cfg.setdefault("makers", {})
    cfg.setdefault("apps", {})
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
    return (photo.stem[:m.start()] + photo.stem[m.end():]).strip(), re.sub(r"[\s_-]+", " ", m[1]).strip().lower()


def theme_of(colour):
    """A tuned background, the colour as #rrggbb, or None if the word is not a colour."""
    from PIL.ImageColor import colormap
    colour = " ".join(colour.lower().replace("-", " ").replace("_", " ").split())
    if colour in ("", "auto", *THEMES):
        return colour
    if colour in SAME:
        return SAME[colour]
    web = colormap.get(colour.replace(" ", ""))
    if colour in COLOURS or web:
        return COLOURS.get(colour) or (web if isinstance(web, str) else "#%02x%02x%02x" % web[:3])
    # Every background is made light, so "dark green" and "green" are the same.
    plain = SHADE.sub("", colour)
    return theme_of(plain) if plain != colour else None


def not_a_colour(colour):
    from difflib import get_close_matches
    from PIL.ImageColor import colormap
    close = get_close_matches(colour, [*THEMES, *SAME, *COLOURS, *colormap], 1, 0.7)
    return f"{colour!r} is not a colour I know. " + (f"Did you mean {close[0]}?" if close else "Use a plain name, such as pink or green.")


def background_of(text):
    """The background for the line in details.txt. Several colours describe the product, so one that suits it is chosen automatically."""
    theme = theme_of(text)
    if theme is not None:
        return theme
    parts = [x for x in re.split(r"[,/&+();]|\band\b", text.lower()) if x.strip()]
    if len(parts) > 1:
        return "" if any(background_of(x) for x in parts) else None
    # "mint green" is mint, and "metallic blue" is blue.
    return next((t for w in re.findall(r"[a-z]+", text.lower()) if (t := theme_of(w))), None)


# Photos can say what they show at the end of their name: "Pen box open 2.png". See AI_INSTRUCTIONS.md.
SHOT = re.compile(r"(?:^|[\s_-])(side|open|table|mix|zoom|size)(?:[\s_-]*\d+)?$", re.I)
NO_AD = ("table", "mix", "zoom", "size")  # a desk, several things, a cut-off product or text, so no clean cut-out


def own_name(photo, folder):
    """The photo's name without the product's name: 'Pen box open 2.png' in the folder 'Pen box' gives 'open 2'."""
    name = split_name(photo)[0]
    return name[len(folder):].strip(" _-") if name.lower().startswith(folder.lower()) else name


def shot(photo, folder):
    """side, open, table, mix, zoom or size for photos that are named after the product, or an empty text."""
    own = own_name(photo, folder)
    m = SHOT.search(own) if own != split_name(photo)[0] else None
    return m[1].lower() if m else ""


def best_photos(photos, folder):
    """Leaves out photos that make no clean ad, and puts each design first, then side views, then open ones."""
    use = [f for f in photos if shot(f, folder) not in NO_AD] or photos
    rank = {"": 0, "side": 1, "open": 2}
    return sorted(use, key=lambda f: rank.get(shot(f, folder), 0))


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
         "hindi_name": d.get("hindi name", ""), "hindi_feature": d.get("hindi feature", ""),
         "theme": background_of(d.get("background", "")), "post_at": None}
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
    is_photo = lambda f: f.suffix.lower() in PHOTO_TYPES and not f.name.startswith(".")
    inner = []
    if not any(map(is_photo, folder.iterdir())):
        # One folder per design inside the product folder.
        inner = [f for d in folder.iterdir() if d.is_dir() and d.name[0] not in "._" and d.name.lower() != "not used"
                 for f in d.iterdir() if is_photo(f)]
        inner = list({f.name: f for f in sorted(inner)}.values())
    found = sorted((f for f in inner or folder.iterdir() if is_photo(f)),
                   key=lambda f: (not f.stem.lower().startswith("main"), natural(split_name(f)[0]), f.name))
    p["photos"] = best_photos(found, folder.name)
    # A video in the folder is used instead of the automatic one.
    films = [f for f in folder.iterdir() if f.suffix.lower() in VIDEO_TYPES and not f.name.startswith(".")]
    p["own_video"] = films[0] if films else None
    if len(films) > 1:
        problems.append("The folder has more than one video. Keep one.")
    if p["theme"] is None:
        problems.append(f"Background in details.txt: {not_a_colour(d['background'].lower())}")
    p["themes"] = {}
    for f in p["photos"]:
        colour = split_name(f)[1]
        if colour is None:
            continue
        p["themes"][f.name] = theme_of(colour)
        if not colour:
            problems.append(f"The photo name {f.name!r} has no colour after bg. Add one, such as bg pink.")
        elif not p["themes"][f.name]:
            problems.append(f"Photo name {f.name!r}: {not_a_colour(colour)}")
    if not p["photos"]:
        problems.append("The folder has no photos.")
    p["left_out"] = [f.name for f in found if f not in p["photos"]]
    if len(p["photos"]) > MAX_PHOTOS:
        # The first photo and those with a name of their own matter most. The order stays as it is.
        nameless = lambda f: bool(CAMERA_NAME.fullmatch(split_name(f)[0])) and split_name(f)[1] is None
        # One open view is enough when there is no room for all.
        opened = [f for f in p["photos"] if shot(f, folder.name) == "open"]
        use = sorted(p["photos"], key=lambda f: (f != p["photos"][0], f in opened[1:], nameless(f)))
        if opened and opened[0] in use[MAX_PHOTOS:]:
            use.insert(1, use.pop(use.index(opened[0])))
        use = use[:MAX_PHOTOS]
        p["left_out"] += [f.name for f in p["photos"] if f not in use]
        p["photos"] = [f for f in p["photos"] if f in use]
    p["problems"] = problems
    h = hashlib.sha256()
    for f in sorted(folder.iterdir()):
        if f.is_file() and not f.name.startswith("."):
            h.update(f.name.encode() + b"\0" + hashlib.sha256(f.read_bytes()).digest())
    for f in inner:
        h.update(f.relative_to(folder).as_posix().encode() + b"\0" + hashlib.sha256(f.read_bytes()).digest())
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


def size_in_name(p):
    return bool(re.search(rf"(?<!\w){re.escape(p['size'])}(?!\w)", p["name"], re.I))


def caption(p, cfg, intro=""):
    # A size that is already in the name is not repeated.
    lines = [p["name"] if size_in_name(p) else f"{p['name']} {p['size']}".strip(), "",
             f"Price: {cfg['currency']}{p['price']} {p['unit']}", f"Minimum order: {p['moq']}"]
    if intro:
        lines[1:1] = ["", intro]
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
    """Products whose approved design still matches the folder, oldest approval first.

    Once the video is out, the approved pictures follow the same evening. Renamed photos do not stop them, but a
    new price, name or other text does."""
    out, posts = [], load_state()["posts"]
    for p in load_products(cfg):
        design = load_design(p["id"])
        same = design.get("inputs") == p["inputs"]
        if "pictures_at" in posts.get(p["id"], {}):
            same = same or design.get("caption") == caption(p, cfg)
        if not p["problems"] and design.get("approved") and same:
            out.append({**p, "design": design})
    return sorted(out, key=lambda p: p["design"]["approved"])


def load_state():
    f = ROOT / "state.json"
    s = json.loads(f.read_text("utf-8")) if f.exists() else {}
    s.setdefault("posts", {})
    s.setdefault("slots", [])
    s.setdefault("apps", {})
    return s


def save_state(s):
    s["slots"] = s["slots"][-60:]
    (ROOT / "state.json").write_text(json.dumps(s, indent=2, ensure_ascii=False) + "\n", "utf-8")
