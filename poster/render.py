"""Turns one product into Instagram-ready JPEGs or an MP4 reel."""
import io
import subprocess
from pathlib import Path

from PIL import Image, ImageCms, ImageDraw, ImageFilter, ImageFont, ImageOps

from .data import SetupError

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()  # iPhone photos
except ImportError:
    pass

ROOT = Path(__file__).resolve().parent.parent
FPS = 30
W = 1080


def font(name, size):
    return ImageFont.truetype(str(ROOT / "fonts" / f"{name}.otf"), size)


def load_photo(path):
    im = ImageOps.exif_transpose(Image.open(path))
    icc = im.info.get("icc_profile")
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        white = Image.new("RGBA", im.size, "white")
        im = Image.alpha_composite(white, im).convert("RGB")
    elif icc:
        try:
            im = ImageCms.profileToProfile(
                im, ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                ImageCms.createProfile("sRGB"), outputMode="RGB")
        except ImageCms.PyCMSError:
            pass
    return im.convert("RGB")


def fit_photo(photo, w, h):
    """Fill the frame, unless that would cut off much of the product."""
    a, b = photo.width / photo.height, w / h
    if min(a, b) / max(a, b) >= 0.78:
        return ImageOps.fit(photo, (w, h), Image.LANCZOS)
    back = ImageOps.fit(photo, (w // 4, h // 4)).filter(ImageFilter.GaussianBlur(14))
    back = back.resize((w, h), Image.BICUBIC)
    front = ImageOps.contain(photo, (w, h), Image.LANCZOS)
    back.paste(front, ((w - front.width) // 2, (h - front.height) // 2))
    return back


def wrap(draw, text, fnt, width, max_lines):
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=fnt) <= width:
            line = trial
        else:
            if line:
                lines.append(line)
            line = word
    lines.append(line)
    if len(lines) > max_lines or any(draw.textlength(x, font=fnt) > width for x in lines):
        return None
    return lines


def fit_lines(draw, text, face, sizes, width, max_lines):
    for size in sizes:
        fnt = font(face, size)
        lines = wrap(draw, text, fnt, width, max_lines)
        if lines:
            return lines, fnt, size
    while text and draw.textlength(text + "…", font=fnt) > width:
        text = text[:-1]
    return [text.rstrip() + "…"], fnt, size


def price_text(p, cfg):
    return f"{cfg['currency']}{p['price']}" if p["price"] else "Ask for price"


def draw_panel(im, p, cfg, top, bottom, right=W - 64):
    """Name, price, minimum order and call to action."""
    c, d, x = cfg["colors"], ImageDraw.Draw(im), 64
    d.rectangle((0, top, W, im.height), fill=c["panel"])
    y = top + 44
    lines, fnt, size = fit_lines(d, p["name"], "InterDisplay-Bold", (62, 54, 46), right - x, 2)
    for line in lines:
        d.text((x, y), line, font=fnt, fill=c["text"])
        y += int(size * 1.16)
    y += 14
    big = font("InterDisplay-ExtraBold", 92)
    price = price_text(p, cfg)
    if d.textlength(price, font=big) > 620:
        big = font("InterDisplay-ExtraBold", 60)
    d.text((x, y + 92), price, font=big, fill=c["accent"], anchor="ls")
    px = x + d.textlength(price, font=big) + 18
    if p["price"] and p["unit"]:
        d.text((px, y + 92), f"per {p['unit']}", font=font("Inter-Medium", 34), fill=c["text"], anchor="ls")
    y += 124
    if p["moq"]:
        text = f"Minimum order: {p['moq']}"
        lines, fnt, _ = fit_lines(d, text, "Inter-Medium", (36, 30), right - x, 1)
        d.text((x, y), lines[0], font=fnt, fill=c["text"])
    d.text((x, bottom), cfg["call_to_action"], font=font("Inter-SemiBold", 34), fill=c["accent"], anchor="ls")
    hf = font("Inter-SemiBold", 34)
    if d.textlength(cfg["call_to_action"], font=hf) + d.textlength(cfg["brand"], font=hf) + 40 < right - x:
        d.text((right, bottom), cfg["brand"], font=hf, fill=c["text"], anchor="rs")


def card(p, cfg, photo):
    im = Image.new("RGB", (W, 1350))
    im.paste(fit_photo(photo, W, 890), (0, 0))
    draw_panel(im, p, cfg, 890, 1350 - 44)
    return im


def save_jpeg(im, path):
    im.save(path, "JPEG", quality=92, subsampling=0)


def end_card(p, cfg):
    c = cfg["colors"]
    im = Image.new("RGB", (W, 1920), c["panel"])
    d = ImageDraw.Draw(im)
    y = 640
    for text, face, sizes, color, n in (
        (cfg["call_to_action"], "InterDisplay-ExtraBold", (104, 88, 72, 56), c["accent"], 3),
        (cfg["handle"], "InterDisplay-Bold", (64, 52, 40), c["text"], 1),
        (p["details"], "Inter-Medium", (42, 36, 30), c["text"], 3),
    ):
        if not text:
            continue
        lines, fnt, size = fit_lines(d, text, face, sizes, W - 200, n)
        for line in lines:
            d.text((100, y), line, font=fnt, fill=color)
            y += int(size * 1.2)
        y += 40
    return im


def reel(p, cfg, photos, path):
    """Slow zoom over each photo with the offer below, then a closing card."""
    ph, over = 1130, 1.18
    big = [fit_photo(x, int(W * over), int(ph * over)) for x in photos]
    # With a single photo, show it twice: the whole product, then a closer look.
    shots = [(b, 1.0, 1 / over) for b in big] if len(big) > 1 else [
        (big[0], 1.0, 0.92), (big[0], 0.74, 0.66)]
    shot_n, end_n, fade = int(2.6 * FPS), int(2.2 * FPS), 10
    base = Image.new("RGB", (W, 1920))
    # Instagram covers the lowest part and the right edge with its own buttons.
    draw_panel(base, p, cfg, ph, 1580, right=W - 150)
    closing = end_card(p, cfg)

    def shot(i, f):
        src, a, b = shots[i]
        z = a + (b - a) * min(f / (shot_n + fade), 1)
        w, h = src.width * z, src.height * z
        x, y = (src.width - w) / 2, (src.height - h) / 2
        return src.resize((W, ph), Image.BILINEAR, box=(x, y, x + w, y + h))

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x1920", "-r", str(FPS), "-i", "-",
           "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-shortest",
           "-vf", "scale=out_color_matrix=bt709:out_range=tv",
           "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-flags", "+cgop", "-g", "60", "-maxrate", "12M", "-bufsize", "24M",
           "-c:a", "aac", "-b:a", "128k", "-use_editlist", "0",
           "-movflags", "+faststart", str(path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    frame = base
    for i in range(len(shots)):
        for f in range(shot_n):
            pic = shot(i, f + (fade if i else 0))
            if i and f < fade:
                pic = Image.blend(shot(i - 1, shot_n + f), pic, (f + 1) / fade)
            frame = base.copy()
            frame.paste(pic, (0, 0))
            proc.stdin.write(frame.tobytes())
    for f in range(end_n):
        out = Image.blend(frame, closing, (f + 1) / fade) if f < fade else closing
        proc.stdin.write(out.tobytes())
    proc.stdin.close()
    if proc.wait():
        raise RuntimeError("ffmpeg could not make the reel")


def render(p, cfg, out_dir):
    """Returns (kind, files). Kind is image, carousel or reel."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    photos = [load_photo(ROOT / "photos" / n) for n in p["photos"]]
    kind = p["format"]
    if kind == "reel":
        f = out_dir / f"{p['id']}.mp4"
        reel(p, cfg, photos, f)
        return kind, [f]
    if kind == "ready":  # Finished designs: nothing is added or cropped.
        files = [out_dir / f"{p['id']}-{i}.jpg" for i in range(1, len(photos[:10]) + 1)]
        for photo, f in zip(photos, files):
            if not 0.8 <= round(photo.width / photo.height, 2) <= 1.91:
                raise SetupError(f"{p['id']}: a finished design must be between 4:5 and 1.91:1, such as 1080 x 1350")
            save_jpeg(photo, f)
        return "carousel" if len(files) > 1 else "image", files
    files = [out_dir / f"{p['id']}-1.jpg"]
    save_jpeg(card(p, cfg, photos[0]), files[0])
    if kind == "carousel":
        for i, photo in enumerate(photos[1:10], 2):
            files.append(out_dir / f"{p['id']}-{i}.jpg")
            save_jpeg(fit_photo(photo, W, 1350), files[-1])
    return kind, files
