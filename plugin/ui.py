"""Keyboards and captions for the editing dashboard (all tiny-text, short callback data)."""
import html

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import config
from logic import color_adjustment, crop, filters, resize, vertical, watermark
from utils import image_utils
from utils.tiny import tiny

ARROWS = {"tl": "↖️", "tc": "⬆️", "tr": "↗️", "ml": "⬅️", "mc": "⏺", "mr": "➡️",
          "bl": "↙️", "bc": "⬇️", "br": "↘️"}
POSITIONS = {"s": ("↖️", "start"), "c": ("⏺", "center"), "e": ("↘️", "end")}


def _b(text, data):
    return InlineKeyboardButton(text=text, callback_data=data)


def _kb(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[list(r) for r in rows])


def _mark(text, on):
    return f"✅ {text}" if on else text


def _back():
    return _b("🔙 " + tiny("back"), "nav:home")


def _apply(data):
    return _b("⚡ " + tiny("apply"), data)


def _custom(data):
    return _b("✏️ " + tiny("custom"), data)


# ---------- keyboards ----------
def main_kb():
    return _kb(
        [_b("✂️ " + tiny("crop"), "nav:crop"), _b("📐 " + tiny("resize"), "nav:resize")],
        [_b("🎛 " + tiny("color adjustment"), "nav:color"), _b("🎨 " + tiny("filters"), "nav:filter")],
        [_b("🔃 " + tiny("rotate"), "nav:rot")],
        [_b("💧 " + tiny("watermark"), "nav:wm")],
        [_b("↩️ " + tiny("undo"), "ctl:undo"), _b("🔄 " + tiny("reset"), "ctl:reset")],
        [_b("💾 " + tiny("save"), "ctl:save"), _b("❌ " + tiny("close"), "ctl:close")],
    )


def crop_kb(p):
    ratios = [
        _b(_mark(label, p["box"] is None and p["ratio"] == v), f"cr:r:{v[0]}:{v[1]}")
        for label, v in crop.RATIOS.items()
    ]
    pos = [
        _b(_mark(f"{emoji} {tiny(name)}", p["pos"] == key), f"cr:p:{key}")
        for key, (emoji, name) in POSITIONS.items()
    ]
    return _kb(ratios[:3], ratios[3:] + [_custom("cr:custom")], pos, [_back(), _apply("cr:apply")])


def resize_kb(p):
    btns = [_b(_mark(f"{w}×{h}", p["size"] == (w, h)), f"rs:p:{w}x{h}") for w, h in resize.PRESETS]
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    lock = "🔒" if p["keep"] else "🔓"
    state = tiny("on" if p["keep"] else "off")
    rows += [
        [_custom("rs:custom")],
        [_b(f"{lock} {tiny('keep aspect')}: {state}", "rs:ar")],
        [_back(), _apply("rs:apply")],
    ]
    return _kb(*rows)


def wm_kb(p):
    return _kb(
        [_b(_mark("📝 " + tiny("set text"), bool(p["text"])), "wm:text"),
         _b(_mark("🖼 " + tiny("set logo"), p["logo"]), "wm:logo")],
        ([_b("🔤 " + tiny("font"), "wm:font")] if p["text"] else [])
        + [_b(_mark("🧭 " + tiny("set direction"), bool(p["dir"])), "wm:dir")],
        [_b("⭕ " + tiny("circle logo") + ": " + tiny(p.get("ring") or "off"), "wm:ring")],
        [_back(), _apply("wm:apply")],
    )


def wmfont_kb(p):
    fonts = watermark.list_fonts()  # numbers match the preview image
    btns = [
        _b(_mark(f"{i}. " + tiny(label), p["font"] == key), f"wm:f:{key}")
        for i, (key, label) in enumerate(fonts, 1) if key != "default"
    ]
    rows = [[_b(_mark("⭐ " + tiny("default") + " (1)", p["font"] == "default"), "wm:f:default")]]
    rows += [btns[i:i + 2] for i in range(0, len(btns), 2)]
    rows.append([_b("🔙 " + tiny("back"), "nav:wm"), _b("✅ " + tiny("done"), "nav:wm")])
    return _kb(*rows)


def color_menu_kb():
    btns = [_b(f"{emoji} {tiny(label)}", f"nav:{key}") for key, (emoji, label, *_r) in color_adjustment.TOOLS.items()]
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    rows.append([_back()])
    return _kb(*rows)


def color_kb(key, p):
    """One keyboard for every color tool: steps, custom, reset, back (to the menu) and apply."""
    steps = ((("➖ 20", -20), ("➖ 10", -10), ("➕ 10", 10), ("➕ 20", 20)),
             (("➖ 5", -5), ("➕ 5", 5)))
    rows = [[_b(label, f"ca:{key}:a:{d}") for label, d in row] for row in steps]
    rows.append([_custom(f"ca:{key}:custom"), _b("♻️ " + tiny("reset"), f"ca:{key}:zero")])
    rows.append([_b("🔙 " + tiny("back"), "nav:color"), _apply(f"ca:{key}:apply")])
    return _kb(*rows)


def filter_kb(p):
    btns = [_b(_mark(tiny(name), p["key"] == key), f"fl:s:{key}") for key, name in filters.NAMES.items()]
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    rows.append([_back(), _apply("fl:apply")])
    return _kb(*rows)


def rot_kb(p):
    op = p["op"]
    turns = [_b(_mark(f"↻ {d}°", op == ("rot", d)), f"ro:r:{d}") for d in (90, 180, 270)]
    flips = [_b(_mark("↔️ " + tiny("flip h"), op == ("flip", "h")), "ro:f:h"),
             _b(_mark("↕️ " + tiny("flip v"), op == ("flip", "v")), "ro:f:v")]
    return _kb(turns, flips, [_custom("ro:custom")], [_back(), _apply("ro:apply")])


def wmdir_kb(p):
    keys = list(watermark.DIRECTIONS)
    rows = [[_b(_mark(ARROWS[k], p["dir"] == k), f"wm:d:{k}") for k in keys[i:i + 3]] for i in (0, 3, 6)]
    rows.append([_b("🔙 " + tiny("back"), "nav:wm")])
    return _kb(*rows)


def panel_kb(s, panel):
    if panel == "crop":
        return crop_kb(s.pending["crop"])
    if panel == "resize":
        return resize_kb(s.pending["resize"])
    if panel == "color":
        return color_menu_kb()
    if panel in color_adjustment.TOOLS:
        return color_kb(panel, s.pending.setdefault(panel, {"value": 0}))
    if panel == "wm":
        return wm_kb(s.pending["wm"])
    if panel == "wmdir":
        return wmdir_kb(s.pending["wm"])
    if panel == "wmfont":
        return wmfont_kb(s.pending["wm"])
    if panel == "filter":
        return filter_kb(s.pending["filter"])
    if panel == "rot":
        return rot_kb(s.pending["rot"])
    return main_kb()


# ---------- captions ----------
def warning(msg) -> str:
    return f"⚠️ {html.escape(str(msg))}"


def _head(s) -> str:
    w, h = image_utils.get_size(s.history.current_path)
    return (
        f"🖼 <b>{tiny('editing dashboard')}</b>\n"
        f"{tiny('size')}: <code>{w}×{h}</code>  •  "
        f"{tiny('edits')}: <code>{s.history.frame_count}/{config.MAX_HISTORY_FRAMES}</code>"
    )


def _crop_panel(s):
    p = s.pending["crop"]
    if p["box"]:
        x, y, w, h = p["box"]
        sel = f"<code>x={x} y={y} {w}×{h}</code>"
    elif p["ratio"]:
        sel = f"<code>{p['ratio'][0]}:{p['ratio'][1]}</code> • {tiny(POSITIONS[p['pos']][1])}"
    else:
        sel = "—"
    return (
        f"✂️ <b>{tiny('crop')}</b>",
        f"{tiny('selected')}: {sel}\n<i>{tiny('start = top/left, end = bottom/right')}</i>",
        f"{tiny('send')} <code>x y width height</code> {tiny('or a ratio like')} <code>5:4</code>",
    )


def _resize_panel(s):
    p = s.pending["resize"]
    if p["size"]:
        w, h = p["size"]
        sel = f"<code>{w or 'auto'}×{h or 'auto'}</code>"
    else:
        sel = "—"
    mode = tiny("fit inside, keep ratio") if p["keep"] else tiny("exact size")
    return (
        f"📐 <b>{tiny('resize')}</b>",
        f"{tiny('target')}: {sel}\n<i>{mode} • {tiny('no enlarging')}</i>",
        f"{tiny('send')} <code>800x600</code> {tiny('or only a width like')} <code>800</code>",
    )


def _wm_panel(s):
    p = s.pending["wm"]
    if p["logo"]:
        content = f"🖼 {tiny('logo ready')}"
    elif p["text"]:
        font = dict(watermark.list_fonts()).get(p["font"], "default")
        content = f"📝 <code>{html.escape(p['text'])}</code> • {tiny(font)}"
    else:
        content = "—"
    d = p["dir"]
    where = f"{ARROWS[d]} {tiny(watermark.DIRECTIONS[d])}" if d else "—"
    if s.awaiting == "wm_logo":
        prompt = tiny("send an image to use as the logo")
    else:
        prompt = tiny(f"send the watermark text (max {watermark.MAX_TEXT} characters)")
    return (
        f"💧 <b>{tiny('watermark')}</b>",
        f"{tiny('content')}: {content}\n{tiny('position')}: {where}\n<i>{tiny('size is chosen automatically.')}</i>",
        prompt,
    )


def _wmdir_panel(s):
    return (f"🧭 <b>{tiny('direction')}</b>", tiny("choose where the watermark goes."), "")


def _wmfont_panel(s):
    p = s.pending["wm"]
    return (
        f"🔤 <b>{tiny('font style')}</b>",
        f"📝 <code>{html.escape(p['text'] or '')}</code> • {tiny(dict(watermark.list_fonts()).get(p['font'], 'default'))}\n<i>{tiny('pick a number. default keeps your text clean and simple.')}</i>",
        "",
    )


def _color_menu_panel(s):
    return (f"🎛 <b>{tiny('color adjustment')}</b>", tiny("pick what you want to adjust."), "")


def _color_panel(key):
    emoji, label, _op, hint = color_adjustment.TOOLS[key]

    def panel(s):
        v = s.pending.setdefault(key, {"value": 0})["value"]
        return (f"{emoji} <b>{tiny(label)}</b>",
                f"{tiny('adjustment')}: <code>{v:+d}%</code>\n<i>{tiny(hint)}</i>",
                tiny("send a number from -100 to 100, like 25 or -10"))
    return panel


def _filter_panel(s):
    key = s.pending["filter"]["key"]
    sel = html.escape(tiny(filters.NAMES[key])) if key else "—"
    return (f"🎨 <b>{tiny('filters')}</b>", f"{tiny('selected')}: {sel}", "")


def _rot_panel(s):
    op = s.pending["rot"]["op"]
    if not op:
        sel = "—"
    elif op[0] == "rot":
        sel = f"<code>{op[1]}° ↻</code>"
    elif op[0] == "flip":
        sel = tiny("flip horizontal" if op[1] == "h" else "flip vertical")
    else:
        sel = f"<code>{op[1]:g}°</code>"
    return (
        f"🔃 <b>{tiny('rotate')} / {tiny('flip')}</b>",
        f"{tiny('selected')}: {sel}\n<i>{tiny('custom angle: positive = clockwise')}</i>",
        tiny("send an angle from -360 to 360, like 15 or -30.5"),
    )


_PANELS = {"crop": _crop_panel, "resize": _resize_panel, "color": _color_menu_panel,
           "wm": _wm_panel, "wmdir": _wmdir_panel, "wmfont": _wmfont_panel,
           "filter": _filter_panel, "rot": _rot_panel,
           **{key: _color_panel(key) for key in color_adjustment.TOOLS}}


def dashboard_caption(s, note=None) -> str:
    text = f"{_head(s)}\n\n{tiny('choose a tool below.')}"
    return text + (f"\n\n{note}" if note else "")


def panel_caption(s, panel, note=None) -> str:
    if panel not in _PANELS:
        return dashboard_caption(s, note)
    title, summary, prompt = _PANELS[panel](s)
    text = f"{_head(s)}\n\n{title}\n{summary}"
    if (s.awaiting or "").startswith(panel):
        text += f"\n\n✏️ {prompt}"
    return text + (f"\n\n{note}" if note else "")
