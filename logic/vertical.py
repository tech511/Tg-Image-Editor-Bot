"""Rotate / flip engine. Pure Pillow, no Telegram code. Angles are clockwise."""
import math
import re

from PIL import Image

_FIXED = {  # clockwise degrees -> Pillow transpose
    90: Image.Transpose.ROTATE_270,
    180: Image.Transpose.ROTATE_180,
    270: Image.Transpose.ROTATE_90,
}


def rotate_fixed(img: Image.Image, degrees: int) -> Image.Image:
    if degrees not in _FIXED:
        raise ValueError("Use 90, 180 or 270 degrees.")
    return img.transpose(_FIXED[degrees])


def flip(img: Image.Image, axis: str) -> Image.Image:
    """axis: 'h' = mirror left/right, 'v' = mirror top/bottom."""
    if axis == "h":
        return img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if axis == "v":
        return img.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    raise ValueError("Unknown flip direction.")


def rotate_custom(img: Image.Image, angle: float, max_pixels: int = None) -> Image.Image:
    """Rotate by any angle; the canvas grows and the corners become transparent."""
    a = angle % 360
    if a == 0:
        raise ValueError("A 0° rotation changes nothing.")
    if a in _FIXED:
        return rotate_fixed(img, int(a))
    w, h = img.size
    rad = math.radians(a)
    nw = abs(w * math.cos(rad)) + abs(h * math.sin(rad))
    nh = abs(w * math.sin(rad)) + abs(h * math.cos(rad))
    if max_pixels and nw * nh > max_pixels:
        raise ValueError("The rotated image would be too large. Resize the image first.")
    return img.convert("RGBA").rotate(-a, resample=Image.Resampling.BICUBIC, expand=True)


def parse_angle(text: str) -> float:
    m = re.fullmatch(r"\s*([+-]?\d+(?:\.\d+)?)\s*°?\s*", text)
    if not m:
        raise ValueError("Send an angle like 15 or -30.5.")
    value = float(m.group(1))
    if not -360 <= value <= 360 or value % 360 == 0:
        raise ValueError("The angle must be between -360 and 360 (not 0).")
    return value
