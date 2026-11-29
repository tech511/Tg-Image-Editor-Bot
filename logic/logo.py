"""Circle-logo maker + circular-badge detector. Pure Pillow, no Telegram code.

make_logo()   turns any image/thumbnail into a round logo with a white or green ring and a
              transparent outside, so watermark.py never has to guess what the background is.
cut_circle()  recognises a round badge (ring + plain outside) and returns it with ONLY the
              outside removed - black (or any colour) INSIDE the badge is never touched."""
from typing import Optional

from PIL import Image, ImageChops, ImageDraw, ImageOps

RINGS = {"white": (255, 255, 255), "green": (46, 204, 113)}
LOGO_SIZE = 1024
_SS = 2  # supersampling for smooth circle edges


def _circle_mask(size, radius, center=None) -> Image.Image:
    w, h = size
    cx, cy = center or (w / 2, h / 2)
    m = Image.new("L", (w * _SS, h * _SS), 0)
    ImageDraw.Draw(m).ellipse(((cx - radius) * _SS, (cy - radius) * _SS,
                               (cx + radius) * _SS, (cy + radius) * _SS), fill=255)
    return m.resize((w, h), Image.Resampling.LANCZOS)


def _flat_rgb(img: Image.Image) -> Image.Image:
    if img.mode == "RGBA":
        bg = Image.new("RGB", img.size, (0, 0, 0))
        bg.paste(img, mask=img.getchannel("A"))
        return bg
    return img.convert("RGB")


def _trim_plain_margins(img: Image.Image) -> Image.Image:
    """Zoom on the main subject when the picture has plain empty margins."""
    w, h = img.size
    corners = [img.getpixel(p) for p in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
    bg = tuple(sorted(c[i] for c in corners)[1] for i in range(3))
    diff = ImageChops.difference(img, Image.new("RGB", img.size, bg))
    mask = ImageChops.lighter(ImageChops.lighter(*diff.split()[:2]), diff.split()[2]).point(lambda v: 255 if v > 28 else 0)
    box = mask.getbbox()
    if not box or (box[2] - box[0]) * (box[3] - box[1]) > w * h * 0.8:
        return img
    px, py = int((box[2] - box[0]) * 0.06), int((box[3] - box[1]) * 0.06)
    return img.crop((max(0, box[0] - px), max(0, box[1] - py), min(w, box[2] + px), min(h, box[3] + py)))


def make_logo(img: Image.Image, ring: str = "white", size: int = LOGO_SIZE) -> Image.Image:
    """Any image -> round RGBA logo (subject centred, coloured ring, transparent outside)."""
    color = RINGS.get(ring, RINGS["white"])
    border = max(6, size // 28)
    inner = size - 2 * border
    photo = ImageOps.fit(_trim_plain_margins(_flat_rgb(img)), (inner, inner),
                         Image.Resampling.LANCZOS, centering=(0.5, 0.5))
    outer_mask = _circle_mask((size, size), size / 2)
    inner_mask = _circle_mask((size, size), size / 2 - border)
    out = Image.new("RGBA", (size, size), color + (255,))
    layer = Image.new("RGB", (size, size), (0, 0, 0))
    layer.paste(photo, (border, border))
    out = Image.composite(layer.convert("RGBA"), out, inner_mask)
    out.putalpha(outer_mask)
    layer.close()
    photo.close()
    return out


def cut_circle(img: Image.Image) -> Optional[Image.Image]:
    """If img is a round badge (distinct ring, plain outside) return it cut to the circle, else None."""
    rgb = _flat_rgb(img)
    w, h = rgb.size
    R = min(w, h) / 2
    cx, cy = w / 2, h / 2
    bg = tuple(sorted(c[i] for c in [rgb.getpixel(p) for p in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))])[1]
               for i in range(3))
    from math import cos, sin, pi
    for step in range(0, 14):  # walk inwards from the edge looking for the ring
        r = R * (0.995 - step * 0.01)
        cols = [rgb.getpixel((min(w - 1, max(0, int(cx + r * cos(a * pi / 90)))),
                              min(h - 1, max(0, int(cy + r * sin(a * pi / 90))))))
                for a in range(180)]
        mean = tuple(sum(c[i] for c in cols) // len(cols) for i in range(3))
        uniform = sum(1 for c in cols if max(abs(c[i] - mean[i]) for i in range(3)) <= 40) / len(cols)
        apart = max(abs(mean[i] - bg[i]) for i in range(3))
        if uniform >= 0.9 and apart > 60:
            # the corners must really be plain, otherwise this is not a badge on a plain backdrop
            corners = [rgb.getpixel(p) for p in ((2, 2), (w - 3, 2), (2, h - 3), (w - 3, h - 3))]
            if all(max(abs(c[i] - bg[i]) for i in range(3)) <= 40 for c in corners):
                out = img.convert("RGBA")
                out.putalpha(_circle_mask((w, h), r + R * 0.012))
                return out
            return None
    return None
