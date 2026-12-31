"""Animated video in the design of the ads, made from the real photos. Free, and it always shows the right product and price."""
import subprocess
import zlib

from ..data import ROOT, SetupError


def make(work, tmp, p, cfg, secrets):
    """work holds product.json and the cut-out photos. Returns the video's path."""
    # Music is optional: put MP3 files that you may use in ads into template/music.
    songs = sorted((ROOT / "template" / "music").glob("*.mp3"))
    song = [str(songs[zlib.crc32(p["id"].encode()) % len(songs)])] if songs else []
    r = subprocess.run(["node", str(ROOT / "template" / "make_reel.js"), str(work), str(tmp), "video", *song],
                       capture_output=True, text=True)
    if r.returncode:
        raise SetupError((r.stderr.strip().splitlines() or ["The video could not be made."])[-1])
    return tmp / f"{work.name}-video.mp4"
