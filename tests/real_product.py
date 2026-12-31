"""Makes everything for one real product folder without saving it to the repository or posting it.

python -m tests.real_product "Folder name" output-folder
"""
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image

from poster import data, designs


def main(name, out):
    cfg = data.load_config()
    p = data.load_product(data.ROOT / "products" / name, cfg)
    assert not p["problems"], p["problems"]
    p["words"], p["notes"] = designs.words(p, cfg)
    files = designs.draw(p, cfg, out)
    assert not p["notes"], p["notes"]
    for f, size in [(f, (1080, 1080)) for f in files] + [("poster.jpg", (1080, 1920))]:
        with Image.open(out / f) as im:
            assert im.size == size, (f, im.size)
    streams = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(out / "video.mp4")],
                                        check=True, capture_output=True, text=True).stdout)
    video, sound = sorted(streams["streams"], key=lambda s: s["codec_type"], reverse=True)
    film = (out / "video.mp4").read_bytes()
    seconds = float(streams["format"]["duration"])
    # What Instagram and Facebook ask of a reel.
    assert (video["codec_name"], video["pix_fmt"], video["width"], video["height"]) == ("h264", "yuv420p", 1080, 1920), video
    assert (sound["codec_name"], sound["sample_rate"]) == ("aac", "48000"), sound
    assert video["r_frame_rate"] == "30/1" and 3 <= seconds <= 90, seconds
    assert film.index(b"moov") < film.index(b"mdat") and b"elst" not in film, "wrong order in the file"
    print(f"{len(files)} pictures, a poster and a video of {seconds:.1f} s, {len(film) / 1e6:.1f} MB")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
