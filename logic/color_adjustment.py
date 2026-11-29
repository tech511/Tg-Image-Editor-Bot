"""Color adjustment engine (brightness, contrast, saturation, sharpness, warmth, tint).
Pure Pillow, no Telegram code. Every tool takes a percent from -100 to +100 and keeps alpha."""
import re

from PIL import Image, ImageEnhance

MIN_VALUE, MAX_VALUE = -100, 100


# ---------------------------------------------------------------- the six tools
def _enhance(cls, factor):
    return lambda img, pct: cls(img).enhance(factor(pct))


def _gains(r=0.0, g=0.0, b=0.0):
    """Per-channel gain (+-fraction at 100%) applied with lookup tables (fast, exact)."""
    def op(img, pct):
        t = pct / 100
        lut = []
        for gain in (r, g, b):
            lut += [max(0, min(255, round(v * (1 + gain * t)))) for v in range(256)]
        return img.point(lut)
    return op


# key -> (emoji, label, operation, hint shown under the value)
TOOLS = {
    "bright": ("☀️", "brightness", _enhance(ImageEnhance.Brightness, lambda p: 1 + p / 100),
               "− darker • + brighter"),
    "contrast": ("🌗", "contrast", _enhance(ImageEnhance.Contrast, lambda p: 1 + p / 100),
                 "− flatter • + punchier"),
    "sat": ("🌈", "saturation", _enhance(ImageEnhance.Color, lambda p: 1 + p / 100),
            "− greyer • + more vivid"),
    "sharp": ("🔍", "sharpness", _enhance(ImageEnhance.Sharpness, lambda p: 1 + (p / 100 if p < 0 else p / 50)),
              "− softer • + crisper"),
    "warm": ("🔥", "warmth", _gains(r=0.20, b=-0.20),
             "− cooler (blue) • + warmer (orange)"),
    "tint": ("🎭", "tint", _gains(r=0.05, g=-0.20, b=0.05),
             "− green • + magenta"),
}


def adjust(img: Image.Image, key: str, percent: int) -> Image.Image:
    """Apply one tool. percent: -100..+100. Alpha is preserved."""
    if key not in TOOLS:
        raise ValueError("Unknown adjustment.")
    percent = max(MIN_VALUE, min(MAX_VALUE, int(percent)))
    if percent == 0:
        raise ValueError("Adjustment is 0, nothing to apply.")
    op = TOOLS[key][2]
    if img.mode == "RGBA":
        r, g, b, a = img.split()
        out = op(Image.merge("RGB", (r, g, b)), percent)
        out.putalpha(a)
        return out
    return op(img if img.mode == "RGB" else img.convert("RGB"), percent)


def parse_custom(text: str, key: str = "") -> int:
    """'20', '+20', '-15', '30%' ... -> int in -100..100 (key kept for per-tool limits later)."""
    m = re.fullmatch(r"\s*([+-]?\d+(?:\.\d+)?)\s*%?\s*", text)
    if not m:
        raise ValueError("Send a number from -100 to 100.")
    value = round(float(m.group(1)))
    if not MIN_VALUE <= value <= MAX_VALUE:
        raise ValueError("The value must be between -100 and 100.")
    return value
