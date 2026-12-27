"""Removes the background from a product photo and crops to the product.

python cut_out.py photo.jpg main.png      Needs requirements-designs.txt.

One model draws clean edges but can lose pale areas on a white background. A second model and
the photo's own colours put such areas back.
"""
import sys

SESSIONS = {}


def ask(model, photo):
    import numpy as np
    from rembg import new_session, remove
    SESSIONS[model] = SESSIONS.get(model) or new_session(model)
    return np.asarray(remove(photo, session=SESSIONS[model], only_mask=True).convert("L"))


def free_memory():
    """The models take several GB, which the browser and ffmpeg need for the video."""
    import gc
    SESSIONS.clear()
    gc.collect()


def find_product(photo):
    """Returns the transparency for an RGB picture, as an array from 0 to 255."""
    import numpy as np
    from scipy import ndimage
    px = max(photo.size) / 1024
    far = lambda mask: ndimage.distance_transform_edt(np.pad(mask, 1, mode="edge"))[1:-1, 1:-1]
    grow, shrink = (lambda m, r: far(~m) <= r * px), (lambda m, r: far(m) > r * px)
    alpha = ask("birefnet-general-lite", photo)

    def put_back(sure, alpha):
        """Restores areas that belong to the product, but only when much of it is missing.

        Small differences are gaps in the product, such as those between spiral rings.
        """
        lost = shrink(sure & (alpha < 128), 4)
        if lost.sum() < 0.08 * sure.sum():
            return alpha
        whole = (sure & grow(lost, 6)) | (alpha >= 128)
        added = shrink(grow(whole, 6), 6) & grow(lost, 14)
        solid = added | (alpha >= 128)
        holes, _ = ndimage.label(ndimage.binary_fill_holes(solid) & ~solid)
        wide = np.unique(holes[shrink(holes > 0, 4)])
        added |= np.isin(holes, wide[wide > 0])
        alpha = np.maximum(alpha, ndimage.gaussian_filter(added * 255.0, 0.6 * px).astype("uint8"))
        # Closes specks, and see-through spots away from the edge.
        gaps, _ = ndimage.label(alpha < 128)
        solid = (np.bincount(gaps.ravel()) < 150 * px * px)[gaps] | (alpha >= 128)
        return np.where(shrink(solid, 2), 255, alpha).astype("uint8")

    # On a plain, colourless background everything colourful is product. A shadow can
    # be tinted, but it fades into the background, while the product has an edge.
    rgb = np.asarray(photo).astype("float32")
    colour = ndimage.gaussian_filter(rgb.max(2) - rgb.min(2), 1.5 * px)
    rim = max(2, round(8 * px))
    frame = np.ones(colour.shape, bool)
    frame[rim:-rim, rim:-rim] = False
    if np.median(colour[frame]) < 8:
        slope = sum(ndimage.gaussian_gradient_magnitude(rgb[..., c], px) for c in range(3)) * px
        parts, _ = ndimage.label(slope < 12)
        behind = np.unique(parts[frame & (colour < 8)])
        faded = grow(np.isin(parts, behind[behind > 0]), 3)
        alpha = put_back((colour > 14) & ~faded, alpha)
    alpha = put_back(ask("u2net", photo) > 200, alpha)

    # Bits of the old background are faint or lie apart from the product.
    parts, count = ndimage.label(alpha > 128)
    if count:
        sizes = np.bincount(parts.ravel())[1:]
        big = np.isin(parts, np.flatnonzero(sizes >= 0.01 * sizes.max()) + 1)
        alpha = np.where(ndimage.binary_dilation(big, iterations=6), alpha, 0)
    return alpha.astype("uint8")


def cut_out(photo, target):
    """Keeps the transparency of a picture that already has no background."""
    from PIL import Image, ImageOps
    from pillow_heif import register_heif_opener
    register_heif_opener()
    with Image.open(photo) as im:
        im = ImageOps.exif_transpose(im)
        im.thumbnail((2400, 2400))
        rgba = im.convert("RGBA")
    if rgba.getchannel("A").getextrema()[0] > 20:
        rgba.putalpha(Image.fromarray(find_product(rgba.convert("RGB"))))
    solid = rgba.getchannel("A").point(lambda a: 255 if a > 20 else 0)
    if solid.histogram()[255] < 0.02 * rgba.width * rgba.height:
        raise ValueError(f"No product could be found in the photo {getattr(photo, 'name', photo)}. Try a plainer background.")
    rgba.crop(solid.getbbox()).save(target)


if __name__ == "__main__":
    cut_out(sys.argv[1], sys.argv[2])
