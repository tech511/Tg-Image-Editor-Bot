"""Filter engine. Pure Pillow, no Telegram code. Alpha channel is preserved."""
from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageOps

# key (used in callback data) -> button name
NAMES = {
    "gray": "grayscale", "bw": "black & white", "sepia": "sepia", "vint": "vintage",
    "blur": "blur", "sharp": "sharpen", "emb": "emboss", "cont": "contour",
    "edge": "edge enhance", "inv": "invert",
}


def _gray(im):
    return ImageOps.grayscale(im).convert("RGB")


def _bw(im):
    g = ImageOps.grayscale(ImageOps.autocontrast(im))
    return g.point(lambda v: 255 if v > 127 else 0).convert("RGB")


def _sepia(im):
    g = ImageOps.autocontrast(ImageOps.grayscale(im))
    return ImageOps.colorize(g, "#2b1a08", "#f5e6c8", mid="#a67c52")


def _vintage(im):
    faded = Image.blend(im, _sepia(im), 0.75)
    faded = ImageEnhance.Brightness(ImageEnhance.Contrast(faded).enhance(0.88)).enhance(1.05)
    vignette = Image.radial_gradient("L").resize(im.size, Image.Resampling.BILINEAR)
    vignette = vignette.point(lambda v: v * v // 255)  # dark edges only
    dark = ImageEnhance.Brightness(faded).enhance(0.5)
    return Image.composite(dark, faded, vignette)


def _blur(im):
    return im.filter(ImageFilter.GaussianBlur(max(2, min(im.size) / 150)))


def _sharp(im):
    return im.filter(ImageFilter.UnsharpMask(radius=max(1.5, min(im.size) / 700), percent=160, threshold=3))


_FUNCS = {
    "gray": _gray, "bw": _bw, "sepia": _sepia, "vint": _vintage, "blur": _blur, "sharp": _sharp,
    "emb": lambda im: im.filter(ImageFilter.EMBOSS),
    "cont": lambda im: im.filter(ImageFilter.CONTOUR),
    "edge": lambda im: im.filter(ImageFilter.EDGE_ENHANCE_MORE),
    "inv": ImageOps.invert,
}


def apply_filter(img: Image.Image, key: str) -> Image.Image:
    fn = _FUNCS.get(key)
    if fn is None:
        raise ValueError("Unknown filter.")
    if img.mode == "RGBA":
        r, g, b, a = img.split()
        out = fn(Image.merge("RGB", (r, g, b)))
        out.putalpha(a)
        return out
    return fn(img)
