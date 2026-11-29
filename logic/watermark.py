"""Watermark engine (text or logo). Pure Pillow, no Telegram code.
Size is chosen automatically from the image size."""
import io
import math
import os
import re
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from logic import logo as circle_logo
from utils import image_utils

# direction code -> readable name (row letter t/m/b + column letter l/c/r)
DIRECTIONS = {
    "tl": "top left", "tc": "top center", "tr": "top right",
    "ml": "middle left", "mc": "center", "mr": "middle right",
    "bl": "bottom left", "bc": "bottom center", "br": "bottom right",
}
MAX_TEXT = 40
LOGO_STORE_SIDE = 1600    # stored logo is shrunk to this (big enough to stay sharp)
WIDTH_RATIO = 0.25        # watermark width  <= 25% of image width
HEIGHT_RATIO = 0.15       # watermark height <= 15% of image height
MARGIN_RATIO = 0.03       # gap from the edges
LOGO_OPACITY = 0.92
BG_TOLERANCE = 22         # colour distance still treated as plain background (gentle)
EDGE_LOW, EDGE_HIGH = 8, 46  # soft anti-aliased edge ramp (alpha 0 -> 255)

# ---------------------------------------------------------------- fonts / styles
# Put your own .ttf/.otf files in the folder below and they become style buttons too.
FONTS_DIR = os.getenv("FONTS_DIR", "fonts")
_FAMILIES = {  # family -> candidate files (first one that loads wins; duplicates are skipped)
    "sans": ["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "arialbd.ttf"],
    "serif": ["DejaVuSerif-Bold.ttf", "LiberationSerif-Bold.ttf", "timesbd.ttf"],
    "mono": ["DejaVuSansMono-Bold.ttf", "LiberationMono-Bold.ttf", "courbd.ttf"],
    "italic": ["DejaVuSans-BoldOblique.ttf", "LiberationSans-BoldItalic.ttf", "arialbi.ttf"],
    "light": ["DejaVuSans.ttf", "LiberationSans-Regular.ttf", "arial.ttf"],
    "narrow": ["DejaVuSansCondensed-Bold.ttf", "LiberationSansNarrow-Bold.ttf"],
    "round": ["Poppins-Bold.ttf", "Montserrat-Bold.ttf", "Ubuntu-B.ttf", "NotoSans-Bold.ttf"],
    "elegant": ["PlayfairDisplay-Bold.ttf", "Lora-Bold.ttf", "NotoSerif-Bold.ttf"],
}
# style key -> (button label, font family, effect). Effect styles work with ANY font,
# so you still get many looks on a server that only has one or two fonts installed.
_STYLES = {
    "default": ("default", "sans", "classic"),
    "serif": ("serif", "serif", "classic"),
    "mono": ("mono", "mono", "classic"),
    "italic": ("italic", "italic", "classic"),
    "light": ("light", "light", "classic"),
    "narrow": ("narrow", "narrow", "classic"),
    "round": ("round", "round", "classic"),
    "elegant": ("elegant", "elegant", "classic"),
    "outline": ("outline", "sans", "outline"),
    "neon": ("neon", "round", "neon"),
    "gold": ("gold", "elegant", "gold"),
    "silver": ("silver", "round", "silver"),
    "3d": ("3d", "sans", "3d"),
    "dark": ("dark", "round", "dark"),
}


@lru_cache(maxsize=1)
def _scan():
    """Find usable fonts once. Returns ({family: path}, {style key: (label, family, effect)})."""
    paths, used = {}, set()
    for fam, names in _FAMILIES.items():
        for name in names:
            try:
                f = ImageFont.truetype(name, 20)
            except OSError:
                continue
            ident = getattr(f, "path", name)
            if ident not in used:  # a family that resolves to an already-used file adds nothing
                used.add(ident)
                paths[fam] = name
            break
    styles = {}
    for key, (label, fam, eff) in _STYLES.items():
        if key == "default":
            styles[key] = (label, "sans", eff)
        elif eff == "classic":
            if fam in paths:
                styles[key] = (label, fam, eff)
        else:
            styles[key] = (label, fam if fam in paths else "sans", eff)
    if os.path.isdir(FONTS_DIR):
        files = sorted(f for f in os.listdir(FONTS_DIR) if f.lower().endswith((".ttf", ".otf")))[:10]
        for i, f in enumerate(files):
            path = os.path.join(FONTS_DIR, f)
            try:
                ImageFont.truetype(path, 20)
            except OSError:
                continue
            paths[f"u{i}"] = path
            styles[f"u{i}"] = (os.path.splitext(f)[0][:14], f"u{i}", "classic")
    return paths, styles


def list_fonts() -> list:
    """[(key, label), ...] - 'default' is always first and always works."""
    return [(k, v[0]) for k, v in _scan()[1].items()]


def _style(key: str):
    styles = _scan()[1]
    return styles.get(key) or styles["default"]


def _font(family: str, size: int):
    paths = _scan()[0]
    path = paths.get(family) or paths.get("sans")
    if path:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)  # Pillow >= 10.1


# ---------------------------------------------------------------- helpers
def clean_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        raise ValueError("The watermark text is empty.")
    if len(text) > MAX_TEXT:
        raise ValueError(f"Keep the text under {MAX_TEXT} characters.")
    return text


def _place(img: Image.Image, layer: Image.Image, direction: str) -> Image.Image:
    if direction not in DIRECTIONS:
        raise ValueError("Choose a direction first.")
    w, h = img.size
    lw, lh = layer.size
    m = max(2, int(min(w, h) * MARGIN_RATIO))
    x = {"l": m, "c": (w - lw) // 2, "r": w - lw - m}[direction[1]]
    y = {"t": m, "m": (h - lh) // 2, "b": h - lh - m}[direction[0]]
    base = img.convert("RGBA")
    base.alpha_composite(layer, dest=(max(0, x), max(0, y)))
    return base if img.mode == "RGBA" else base.convert("RGB")


# ---------------------------------------------------------------- logo
def _border_points(w: int, h: int):
    pts = [(x, 0) for x in range(0, w, 2)] + [(x, h - 1) for x in range(0, w, 2)]
    return pts + [(0, y) for y in range(0, h, 2)] + [(w - 1, y) for y in range(0, h, 2)]


def _resize_rgba(im: Image.Image, scale: float) -> Image.Image:
    """High-quality resize with premultiplied alpha (no dark/white fringes at the edges)."""
    size = (max(1, round(im.width * scale)), max(1, round(im.height * scale)))
    return im.convert("RGBa").resize(size, Image.Resampling.LANCZOS, reducing_gap=3.0).convert("RGBA")


def _remove_background(logo: Image.Image):
    """Gently remove a plain background that touches the edges (white, black, any single colour).
    Only edge-connected background is removed, so light/dark parts INSIDE the logo survive,
    and the edge is anti-aliased (no erosion, no hard cut).
    Returns (RGBA image, True if the logo now has a transparent background)."""
    alpha = logo.getchannel("A")
    if alpha.getextrema()[0] < 200:
        return logo, True  # already transparent
    rgb = logo.convert("RGB")
    w, h = rgb.size
    pts = _border_points(w, h)
    border = [rgb.getpixel(p) for p in pts]
    bg = tuple(sorted(c[i] for c in border)[len(border) // 2] for i in range(3))
    close = sum(1 for c in border if max(abs(c[i] - bg[i]) for i in range(3)) <= BG_TOLERANCE * 2)
    if close / len(border) < 0.7:
        return logo, False  # background is not a plain colour

    diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, bg))
    r, g, b = diff.split()
    dist = ImageChops.lighter(ImageChops.lighter(r, g), b)  # 0 = same as background
    region = dist.point(lambda v: 255 if v <= BG_TOLERANCE else 0)
    for p in pts:  # flood only the background connected to the edges
        if region.getpixel(p) == 255:
            ImageDraw.floodfill(region, p, 128)
    bgmask = region.point(lambda v: 255 if v == 128 else 0)
    # soft rim: just outside the background, alpha follows how far each pixel is from bg colour
    rim = ImageChops.subtract(bgmask.filter(ImageFilter.MaxFilter(5)), bgmask)
    ramp = dist.point(lambda v: max(0, min(255, (v - EDGE_LOW) * 255 // (EDGE_HIGH - EDGE_LOW))))
    keep = Image.composite(ramp, ImageChops.invert(bgmask), rim)
    kept = sum(keep.histogram()[128:])
    if kept < w * h * 0.02 or kept > w * h * 0.995:
        return logo, False  # would erase the logo, or there was nothing to remove
    out = logo.copy()
    out.putalpha(keep)
    return out, True


def prepare_logo(raw_path: str, dest_png: str, ring=None) -> bool:
    """Validate an uploaded logo and store a clean PNG.
    ring='white'|'green' -> build a round logo with that border (logic/logo.py).
    Otherwise: a round badge is cut at its circle (inside is never touched); anything else
    gets the gentle plain-background removal. Returns True when the logo has transparency."""
    image_utils.validate_image(raw_path)  # raises ImageError
    img = image_utils.open_image(raw_path)
    try:
        logo = img.convert("RGBA")
    finally:
        img.close()
    if ring:
        logo = circle_logo.make_logo(logo, ring)
        removed = True
    else:
        removed = False
        if logo.getchannel("A").getextrema()[0] >= 200:  # opaque: is it a round badge?
            small = logo
            if max(logo.size) > LOGO_STORE_SIDE:
                small = _resize_rgba(logo, LOGO_STORE_SIDE / max(logo.size))
            cut = circle_logo.cut_circle(small)
            if cut is not None:
                logo, removed = cut, True
        if not removed:
            logo, removed = _remove_background(logo)  # on the full-resolution logo
    if max(logo.size) > LOGO_STORE_SIDE:
        logo = _resize_rgba(logo, LOGO_STORE_SIDE / max(logo.size))
    bbox = logo.getchannel("A").getbbox()
    if bbox:
        logo = logo.crop(bbox)
    logo.save(dest_png, "PNG")
    logo.close()
    return removed


def apply_logo(img: Image.Image, logo_path: str, direction: str) -> Image.Image:
    """Logo only (no background) with a soft drop shadow for a premium look."""
    w, h = img.size
    with Image.open(logo_path) as src:
        logo = src.convert("RGBA")
    scale = min(w * WIDTH_RATIO / logo.width, h * HEIGHT_RATIO / logo.height)
    size = (max(1, int(logo.width * scale)), max(1, int(logo.height * scale)))
    small = _resize_rgba(logo, size[0] / logo.width)
    logo.close()

    alpha = small.getchannel("A")
    small.putalpha(alpha.point(lambda v: int(v * LOGO_OPACITY)))
    pad = max(4, size[1] // 5)
    off = max(1, size[1] // 30)
    layer = Image.new("RGBA", (size[0] + 2 * pad, size[1] + 2 * pad), (0, 0, 0, 0))
    for dy, blur, op in ((off * 3, max(2, size[1] / 12), 0.30), (off, max(1, size[1] / 40), 0.35)):
        sh = Image.new("RGBA", size, (0, 0, 0, 0))
        sh.putalpha(alpha.point(lambda v, op=op: int(v * op)))
        part = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        part.alpha_composite(sh, (pad, pad + dy))
        layer.alpha_composite(part.filter(ImageFilter.GaussianBlur(blur)))
        sh.close()
        part.close()
    layer.alpha_composite(small, (pad, pad))
    small.close()
    try:
        return _place(img, layer, direction)
    finally:
        layer.close()


# ---------------------------------------------------------------- text
def _mask(dims, origin, text, font, stroke=0):
    m = Image.new("L", dims, 0)
    ImageDraw.Draw(m).text(origin, text, font=font, fill=255, stroke_width=stroke)
    return m


def _tint(mask, color, opacity=1.0):
    layer = Image.new("RGBA", mask.size, tuple(color) + (255,))
    layer.putalpha(mask.point(lambda v: int(v * opacity)))
    return layer


def _glow(mask, color, radius, strength):
    g = mask.filter(ImageFilter.GaussianBlur(radius)).point(lambda v: min(255, int(v * strength)))
    return _tint(g, color)


def _shadow(mask, off, blur, opacity):
    sh = ImageChops.offset(mask, off, off).filter(ImageFilter.GaussianBlur(blur))
    return _tint(sh, (0, 0, 0), opacity)


def _metal(dims, top, mid):
    g = Image.linear_gradient("L").resize(dims)  # black top -> white bottom
    return ImageOps.colorize(g, black=top, white=top, mid=mid).convert("RGBA")


def _text_layer(text: str, style: str, size: int) -> Image.Image:
    """Transparent RGBA layer holding the styled text."""
    _, fam, eff = _style(style)
    font = _font(fam, size)
    l, t, r, b = font.getbbox(text)
    pad = max(4, size // 2 if eff in ("neon", "dark") else size // 3)
    dims, org = (r - l + 2 * pad, b - t + 2 * pad), (pad - l, pad - t)
    fill = _mask(dims, org, text, font)
    layer = Image.new("RGBA", dims, (0, 0, 0, 0))
    off, blur = max(1, size // 18), max(1, size / 16)
    if eff == "outline":
        stroke = _mask(dims, org, text, font, max(2, size // 14))
        layer.alpha_composite(_shadow(stroke, off, blur, 0.5))
        layer.alpha_composite(_tint(stroke, (14, 14, 18), 0.95))
        layer.alpha_composite(_tint(fill, (255, 255, 255)))
    elif eff == "neon":
        layer.alpha_composite(_glow(fill, (0, 200, 255), size / 4, 2.2))
        layer.alpha_composite(_glow(fill, (0, 200, 255), size / 12, 2.5))
        layer.alpha_composite(_tint(fill, (225, 255, 255)))
    elif eff in ("gold", "silver"):
        top, mid, edge = (((255, 238, 170), (196, 136, 36), (92, 58, 10)) if eff == "gold"
                          else ((250, 252, 255), (150, 160, 175), (50, 55, 65)))
        stroke = _mask(dims, org, text, font, max(1, size // 28))
        layer.alpha_composite(_shadow(stroke, off, blur, 0.6))
        layer.alpha_composite(_tint(stroke, edge))
        metal = _metal(dims, top, mid)
        metal.putalpha(fill)
        layer.alpha_composite(metal)
    elif eff == "3d":
        depth = max(2, size // 12)
        layer.alpha_composite(_shadow(fill, depth + off, blur, 0.5))
        for i in range(depth, 0, -1):
            layer.alpha_composite(_tint(ImageChops.offset(fill, i, i), (66, 70, 90)))
        layer.alpha_composite(_tint(fill, (255, 255, 255)))
    elif eff == "dark":
        layer.alpha_composite(_glow(fill, (255, 255, 255), size / 8, 3.0))
        layer.alpha_composite(_tint(fill, (24, 24, 30)))
    else:  # classic: white + soft shadow
        layer.alpha_composite(_shadow(fill, off, blur, 0.69))
        layer.alpha_composite(_tint(fill, (255, 255, 255), 0.94))
    return layer


def _fit_size(text: str, family: str, max_w: float, max_h: float, cap: int = 400) -> int:
    l, t, r, b = _font(family, 100).getbbox(text)
    scale = min(max_w / max(1, r - l), max_h / max(1, b - t))
    return max(10, min(cap, int(100 * scale)))


def apply_text(img: Image.Image, text: str, direction: str, font_key: str = "default") -> Image.Image:
    """Styled text watermark, sized automatically. font_key = a style key from list_fonts()."""
    text = clean_text(text)
    w, h = img.size
    size = _fit_size(text, _style(font_key)[1], w * WIDTH_RATIO, h * HEIGHT_RATIO, cap=10_000)
    layer = _text_layer(text, font_key, size)
    try:
        return _place(img, layer, direction)
    finally:
        layer.close()


# ---------------------------------------------------------------- previews (shown inside the bot)
def _jpeg(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=88)
    return buf.getvalue()


def font_sheet(text: str) -> bytes:
    """One image showing the user's own text in every style (numbers match the buttons)."""
    text = clean_text(text)
    styles = list_fonts()
    cols, cw, ch = 2, 500, 128
    rows = math.ceil(len(styles) / cols)
    sheet = ImageOps.colorize(Image.linear_gradient("L").resize((cols * cw, rows * ch + 8)),
                              (16, 18, 26), (36, 40, 56)).convert("RGBA")
    draw = ImageDraw.Draw(sheet)
    small = _font("default", 17)
    for i, (key, label) in enumerate(styles):
        x0, y0 = (i % cols) * cw + 8, (i // cols) * ch + 8
        draw.rounded_rectangle((x0, y0, x0 + cw - 16, y0 + ch - 12), 14, fill=(27, 30, 42), outline=(70, 76, 98), width=2)
        draw.text((x0 + 14, y0 + 8), f"{i + 1}. {label}", font=small, fill=(212, 175, 55) if key == "default" else (150, 158, 182))
        size = _fit_size(text, _style(key)[1], cw - 90, ch - 70, cap=64)
        layer = _text_layer(text, key, size)
        sheet.alpha_composite(layer, (max(0, x0 + (cw - 16 - layer.width) // 2),
                                      max(0, y0 + 14 + (ch - 26 - layer.height) // 2)))
        layer.close()
    return _jpeg(sheet)


def logo_preview(logo_path: str) -> bytes:
    """The processed logo (background removed) on a dark premium backdrop."""
    W, H = 1000, 640
    canvas = ImageOps.colorize(Image.linear_gradient("L").resize((W, H)), (16, 18, 26), (38, 42, 58)).convert("RGBA")
    ImageDraw.Draw(canvas).rounded_rectangle((14, 14, W - 14, H - 14), 22, outline=(212, 175, 55), width=2)
    with Image.open(logo_path) as src:
        logo = src.convert("RGBA")
    logo.thumbnail((int(W * 0.62), int(H * 0.62)), Image.Resampling.LANCZOS)
    x, y = (W - logo.width) // 2, (H - logo.height) // 2
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh.paste(Image.new("RGBA", logo.size, (0, 0, 0, 150)), (x, y + 10), logo.getchannel("A"))
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(14)))
    canvas.alpha_composite(logo, (x, y))
    logo.close()
    return _jpeg(canvas)
