"""Reads config.json, products.csv and state.json."""
import csv
import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent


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


def load_products(cfg):
    problems, out, seen = [], [], set()
    with open(ROOT / "products.csv", encoding="utf-8-sig", newline="") as f:
        for n, row in enumerate(csv.DictReader(f), 2):
            p = {k.strip().lower(): (v or "").strip() for k, v in row.items() if isinstance(k, str)}
            if not any(p.values()):
                continue
            for k in ("id", "name", "price", "unit", "moq", "details", "photos", "format", "post_at"):
                p.setdefault(k, "")
            if not re.fullmatch(r"[A-Za-z0-9_-]+", p["id"]):
                problems.append(f"row {n}: id {p['id']!r} may use only letters, numbers, - and _")
            if p["id"].lower() in seen:
                problems.append(f"row {n}: id {p['id']} is used twice")
            seen.add(p["id"].lower())
            if not p["name"]:
                problems.append(f"row {n}: name is empty")
            p["photos"] = [x.strip() for x in p["photos"].split(";") if x.strip()]
            if not p["photos"]:
                problems.append(f"row {n}: no photo listed")
            for x in p["photos"]:
                if Path(x).name != x or not (ROOT / "photos" / x).is_file():
                    problems.append(f"row {n}: photos/{x} was not found (capital letters matter)")
            p["format"] = p["format"].lower() or ("carousel" if len(p["photos"]) > 1 else "image")
            if p["format"] == "carousel" and len(p["photos"]) < 2:
                p["format"] = "image"
            if p["format"] not in ("image", "carousel", "reel"):
                problems.append(f"row {n}: format must be image, carousel or reel")
            if p["post_at"]:
                try:
                    p["post_at"] = datetime.strptime(p["post_at"], "%Y-%m-%d %H:%M").replace(
                        tzinfo=ZoneInfo(cfg["timezone"]))
                except ValueError:
                    problems.append(f"row {n}: post_at must look like 2027-01-31 18:30")
            out.append(p)
    if problems:
        raise SetupError("products.csv needs fixing:\n  " + "\n  ".join(problems))
    return out


def caption(p, cfg):
    lines = [p["name"], ""]
    if p["price"]:
        lines.append(f"Price: {cfg['currency']}{p['price']}" + (f" per {p['unit']}" if p["unit"] else ""))
    if p["moq"]:
        lines.append(f"Minimum order: {p['moq']}")
    if p["details"]:
        lines.append(p["details"])
    tags = " ".join("#" + t.lstrip("#") for t in cfg["hashtags"][:30])
    tail = f"\n\n{cfg['call_to_action']} {cfg['handle']}\n\n{tags}".rstrip()
    return "\n".join(lines)[:2200 - len(tail)] + tail


def load_state():
    f = ROOT / "state.json"
    s = json.loads(f.read_text("utf-8")) if f.exists() else {}
    s.setdefault("posts", {})
    s.setdefault("slots", [])
    s.setdefault("token", {})
    return s


def save_state(s):
    s["slots"] = s["slots"][-60:]
    (ROOT / "state.json").write_text(json.dumps(s, indent=2, ensure_ascii=False) + "\n", "utf-8")
