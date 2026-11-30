"""Filter engine. Pure Pillow, no Telegram code. Alpha channel is preserved.

Every filter has a CAPACITY from 0 to 100 (like the color-adjustment tools):
  0   = nothing changes (the bot refuses to apply it)
  100 = full filter
Filters are listed 10 per page (see PER_PAGE / PAGES), so the UI can show them page by page.
To add a new filter: write a function, add it to NAMES (+ ICONS) and _FUNCS. That's all.
"""
import math
import re

from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageOps

MIN_CAPACITY, MAX_CAPACITY = 0, 100
PER_PAGE = 10

# key (used in callback data) -> button name.  Order = order on the pages (10 per page).
NAMES = {
    # ---- page 1: classic ----
    "gray": "grayscale", "bw": "black & white", "sepia": "sepia", "vint": "vintage",
    "blur": "blur", "sharp": "sharpen", "emb": "emboss", "cont": "contour",
    "edge": "edge enhance", "inv": "invert",
    # ---- page 2: glam & mood ----
    "glow": "glow up", "shiny": "shiny", "dream": "dreamy", "hdr": "hdr",
    "cine": "cinematic", "gold": "golden hour", "icy": "icy blue", "matte": "matte fade",
    "noir": "noir", "pop": "vivid pop",
}
ICONS = {
    "gray": "⚫", "bw": "🏁", "sepia": "🟤", "vint": "📷", "blur": "🌫", "sharp": "🔪",
    "emb": "🗿", "cont": "✏️", "edge": "📐", "inv": "🔄",
    "glow": "✨", "shiny": "💎", "dream": "☁️", "hdr": "🌄", "cine": "🎬",
    "gold": "🌅", "icy": "❄️", "matte": "🎞", "noir": "🎩", "pop": "🍭",
}
PAGES = math.ceil(len(NAMES) / PER_PAGE)


def page_keys(page: int) -> list:
    """Filter keys shown on one page (page starts at 0)."""
    page = max(0, min(PAGES - 1, page))
    return list(NAMES)[page * PER_PAGE:(page + 1) * PER_PAGE]


# ---------------------------------------------------------------- small helpers
def _size(im):
    return min(im.size)


def _gauss(im, radius):
    return im.filter(ImageFilter.GaussianBlur(max(0.1, radius)))


def _gains(im, r=1.0, g=1.0, b=1.0):
    """Per-channel multiplier through lookup tables (fast and exact)."""
    lut = []
    for gain in (r, g, b):
        lut += [max(0, min(255, round(v * gain))) for v in range(256)]
    return im.point(lut)


def _vignette(im, strength):
    """Darken the edges. strength 0..1."""
    mask = Image.radial_gradient("L").resize(im.size, Image.Resampling.BILINEAR)
    mask = mask.point(lambda v: int(strength * (v * v // 255)))
    return Image.composite(ImageEnhance.Brightness(im).enhance(0.35), im, mask)


def _contrast(im, f):
    return ImageEnhance.Contrast(im).enhance(f)


def _color(im, f):
    return ImageEnhance.Color(im).enhance(f)


def _bright(im, f):
    return ImageEnhance.Brightness(im).enhance(f)


# ---------------------------------------------------------------- page 1 (full strength versions)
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
    faded = _bright(_contrast(faded, 0.88), 1.05)
    return _vignette(faded, 1.0)


def _emboss(im):
    return im.filter(ImageFilter.EMBOSS)


def _contour(im):
    return im.filter(ImageFilter.CONTOUR)


def _edge(im):
    return im.filter(ImageFilter.EDGE_ENHANCE_MORE)


# ---------------------------------------------------------------- page 2 (full strength versions)
def _glow(im):
    """Bloom: bright areas bleed a soft light around them."""
    highlights = im.point(lambda v: min(255, max(0, v - 110) * 255 // 145))
    halo = _gauss(highlights, _size(im) / 35)
    out = ImageChops.screen(im, halo.point(lambda v: int(v * 0.85)))
    return _color(_contrast(out, 1.05), 1.15)


def _shiny(im):
    """Crisp detail + glossy specular highlights."""
    out = im.filter(ImageFilter.UnsharpMask(radius=max(1.5, _size(im) / 500), percent=170, threshold=2))
    out = _color(_contrast(out, 1.15), 1.2)
    spec = out.point(lambda v: min(255, max(0, v - 185) * 4))
    spec = _gauss(spec, _size(im) / 150)
    return ImageChops.screen(out, spec)


def _dreamy(im):
    """Soft focus with a light, airy lift."""
    out = Image.blend(im, _gauss(im, _size(im) / 60), 0.6)
    return _color(_bright(out, 1.07), 1.08)


def _hdr(im):
    """Strong local contrast + rich colour."""
    out = im.filter(ImageFilter.UnsharpMask(radius=max(2, _size(im) / 40), percent=130, threshold=0))
    out = _color(ImageOps.autocontrast(out, cutoff=1), 1.25)
    return out.filter(ImageFilter.UnsharpMask(radius=max(1, _size(im) / 700), percent=80, threshold=2))


def _cinematic(im):
    """Teal shadows, orange highlights, a touch of vignette."""
    tinted = ImageOps.colorize(ImageOps.grayscale(im), "#06283a", "#ffd2a6", mid="#6e6b68")
    out = _color(_contrast(Image.blend(im, tinted, 0.30), 1.12), 1.05)
    return _vignette(out, 0.45)


def _golden(im):
    """Warm sunset light."""
    out = _gains(im, r=1.12, g=1.03, b=0.80)
    return _bright(_color(_contrast(out, 1.05), 1.1), 1.04)


def _icy(im):
    """Cold blue winter tone."""
    out = _gains(im, r=0.86, g=0.99, b=1.16)
    return _bright(_contrast(out, 1.05), 1.02)


def _matte(im):
    """Faded film look: blacks are lifted, whites are softened."""
    lut = []
    for lo, hi in ((34, 238), (30, 236), (38, 240)):  # tiny difference per channel = film tint
        lut += [round(lo + v * (hi - lo) / 255) for v in range(256)]
    return _color(im.point(lut), 0.88)


def _noir(im):
    """Dramatic high-contrast black & white with dark corners."""
    g = _contrast(ImageOps.autocontrast(ImageOps.grayscale(im), cutoff=1), 1.35).convert("RGB")
    return _vignette(g, 0.8)


def _pop(im):
    """Punchy, vivid colours."""
    out = _bright(_contrast(_color(im, 1.6), 1.15), 1.03)
    return out.filter(ImageFilter.UnsharpMask(radius=max(1, _size(im) / 700), percent=60, threshold=3))


# ---------------------------------------------------------------- strength handling
def _mixed(full):
    """capacity t (0..1): fade between the original and the full-strength filter."""
    return lambda im, t: Image.blend(im, full(im), t)


def _blur(im, t):  # radius grows with capacity (a fade of a blur looks like a ghost image)
    return _gauss(im, t * max(2, _size(im) / 150))


def _sharp(im, t):
    radius = max(1.5, _size(im) / 700)
    return im.filter(ImageFilter.UnsharpMask(radius=radius, percent=max(1, int(160 * t)), threshold=3))


_FUNCS = {
    "gray": _mixed(_gray), "bw": _mixed(_bw), "sepia": _mixed(_sepia), "vint": _mixed(_vintage),
    "blur": _blur, "sharp": _sharp, "emb": _mixed(_emboss), "cont": _mixed(_contour),
    "edge": _mixed(_edge), "inv": _mixed(ImageOps.invert),
    "glow": _mixed(_glow), "shiny": _mixed(_shiny), "dream": _mixed(_dreamy), "hdr": _mixed(_hdr),
    "cine": _mixed(_cinematic), "gold": _mixed(_golden), "icy": _mixed(_icy),
    "matte": _mixed(_matte), "noir": _mixed(_noir), "pop": _mixed(_pop),
}
assert set(_FUNCS) == set(NAMES) == set(ICONS), "NAMES, ICONS and _FUNCS must list the same filters"


def apply_filter(img: Image.Image, key: str, capacity: int = MAX_CAPACITY) -> Image.Image:
    """Apply one filter. capacity: 0..100 (100 = full). Alpha is preserved."""
    fn = _FUNCS.get(key)
    if fn is None:
        raise ValueError("Unknown filter.")
    capacity = max(MIN_CAPACITY, min(MAX_CAPACITY, int(capacity)))
    if capacity == 0:
        raise ValueError("Capacity is 0, nothing to apply.")
    t = capacity / 100
    if img.mode == "RGBA":
        r, g, b, a = img.split()
        out = fn(Image.merge("RGB", (r, g, b)), t)
        out.putalpha(a)
        return out
    return fn(img if img.mode == "RGB" else img.convert("RGB"), t)


def parse_capacity(text: str) -> int:
    """'60', '60%', ' 45.5 ' ... -> int in 0..100."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*%?\s*", text or "")
    if not m:
        raise ValueError("Send a number from 0 to 100.")
    value = round(float(m.group(1)))
    if not MIN_CAPACITY <= value <= MAX_CAPACITY:
        raise ValueError("The capacity must be between 0 and 100.")
    return value
