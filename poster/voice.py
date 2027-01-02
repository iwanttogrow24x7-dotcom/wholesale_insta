"""Adds the spoken Hindi text to a product's video. config.json has the text, details.txt the product's name and feature."""
import json
import re
import subprocess
from pathlib import Path

from . import plugins
from .data import SetupError

SPOKEN = Path(__file__).with_name("spoken.json")
START, GAP, END = 0.3, 0.35, 0.4  # seconds before, between and after the two parts
ENDING = 5.8  # the price and the contact are on the screen for the last 6 seconds of the automatic video


def fits(text):
    # Other letters and digits are often read out wrongly.
    return bool(re.fullmatch(r"[\u0900-\u097F\s,-]+", text)) and len(text) <= 40


def script(p, cfg):
    """The two parts to say: the product, then how to order."""
    name, feature = p.get("hindi_name", ""), p.get("hindi_feature", "")
    if name and feature and not (fits(name) and fits(feature)):
        # Shorter words for the voice, when those in details.txt are too long or have digits.
        name, feature = json.loads(SPOKEN.read_text("utf-8")).get(p.get("id"), (name, feature))
    missing = " and ".join(k for k, v in (("Hindi name", name), ("Hindi feature", feature)) if not v)
    if missing:
        raise SetupError(f"add {missing} to details.txt.")
    for text in (name, feature):
        if not fits(text):
            raise SetupError(f"{text!r} in details.txt must be 2 to 4 words in Hindi letters, without digits.")
    parts = cfg.get("voice_script") or []
    if len(parts) != 2:
        raise SetupError('"voice_script" in config.json must have two parts.')
    return [t.replace("{NAME}", name).replace("{FEATURE}", feature) for t in parts]


def speak(p, cfg, tmp):
    """Returns the sound files, or None if the voice is switched off."""
    maker = cfg["makers"].get("voice", "none")
    if maker == "none":
        return None
    plugin = plugins.load("voices", maker)
    return plugin.make(script(p, cfg), tmp, cfg, plugins.secrets(plugin))


def seconds(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)], capture_output=True, text=True)
    return float(r.stdout)


def shortest(parts):
    """How long the video must be for everything to be said."""
    return START + sum(map(seconds, parts)) + GAP + END


def add(film, parts, target):
    """Lays the voice over the video's own sound. How to order is said while the price is on the screen."""
    first, second = map(seconds, parts)
    length = seconds(film)
    if length + 0.05 < shortest(parts):
        raise SetupError("the video is too short for the Hindi text.")
    later = min(max(START + first + GAP, length - ENDING), length - second - END)
    say = lambda n, at: f"[{n}:a]aresample=48000,adelay={round(at * 1000)}:all=1[v{n}]"
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(film), "-i", str(parts[0]), "-i", str(parts[1]), "-filter_complex",
                        f"{say(1, START)};{say(2, later)};[v1][v2]amix=inputs=2:normalize=0:duration=longest,loudnorm=I=-16:TP=-1.5,"
                        "aresample=48000,pan=stereo|c0=c0|c1=c0,apad[v];[0:a]volume=0.2[m];[m][v]amix=inputs=2:normalize=0:duration=first,"
                        "alimiter=limit=0.9:level=0[a]",
                        "-map", "0:v:0", "-map", "[a]", "-t", f"{length:.3f}", "-c:v", "copy", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "128k",
                        "-use_editlist", "0", "-movflags", "+faststart", str(target)], capture_output=True, text=True)
    if r.returncode:
        raise SetupError("the voice could not be added to the video.")


def make_room(work, parts):
    """Asks the video maker for a video that is long enough."""
    spec = json.loads((work / "product.json").read_text("utf-8"))
    (work / "product.json").write_text(json.dumps({**spec, "min_seconds": shortest(parts)}), "utf-8")
