"""Final 'recipe' applied when the user presses Save: standard 1080p resolution + clean sharpening.
If preparing/sending takes longer than a moment, a live progress bar is shown (refreshes every 2 s)."""
import asyncio
import logging
import os
import time
from typing import Callable

from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import FSInputFile
from PIL import Image, ImageFilter

from plugin import tracker
from plugin.session import job_slots
from utils import image_utils
from utils.tiny import tiny

log = logging.getLogger(__name__)

LONG_SIDE, SHORT_SIDE = 1920, 1080   # 1080p box: 1920x1080 landscape, 1080x1920 portrait, 1080x1080 square
SHOW_BAR_AFTER = 2.0                 # seconds before the progress bar appears
REFRESH_EVERY = 2.0                  # seconds between bar updates
BAR_WIDTH = 10


# ---------------------------------------------------------------- image work (runs in a worker thread)
def target_size(w: int, h: int) -> tuple:
    """Largest size that fits the 1080p box for this orientation, aspect ratio kept (no cropping)."""
    if w == h:
        box = (SHORT_SIDE, SHORT_SIDE)
    else:
        box = (LONG_SIDE, SHORT_SIDE) if w > h else (SHORT_SIDE, LONG_SIDE)
    scale = min(box[0] / w, box[1] / h)
    return max(1, round(w * scale)), max(1, round(h * scale))


def enhance_image(src_path: str, out_dir: str, report: Callable[[int, str], None] = lambda p, t: None) -> tuple:
    """Resize to standard 1080p with Lanczos + gentle sharpening. Returns (path, (w, h))."""
    report(10, "opening")
    with image_utils.open_image(src_path) as img:
        w, h = img.size
        tw, th = target_size(w, h)
        report(30, "resizing")
        if (tw, th) != (w, h):
            work = img.convert("RGBa") if img.mode == "RGBA" else img  # premultiplied: no edge halos
            out = work.resize((tw, th), Image.Resampling.LANCZOS, reducing_gap=3.0)
            if img.mode == "RGBA":
                out = out.convert("RGBA")
        else:
            out = img.copy()
        upscaled = tw > w
        report(65, "sharpening")
        # upscaled images need a bit more crispness than downscaled ones
        sharp = ImageFilter.UnsharpMask(radius=1.2, percent=90 if upscaled else 45, threshold=3)
        if out.mode == "RGBA":
            r, g, b, a = out.split()
            rgb = Image.merge("RGB", (r, g, b)).filter(sharp)
            rgb.putalpha(a)
            out = rgb
        else:
            out = out.filter(sharp)
        report(85, "saving")
        path = os.path.join(out_dir, "final_1080p" + image_utils.frame_extension(out))
        image_utils.save_image(out, path)
        out.close()
    return path, (tw, th)


# ---------------------------------------------------------------- progress bar
class Progress:
    def __init__(self):
        self.value, self.stage, self.started = 0, "starting", time.monotonic()

    def set(self, value: int, stage: str) -> None:  # called from the worker thread too
        self.value, self.stage = value, stage

    def render(self) -> str:
        filled = int(BAR_WIDTH * self.value / 100)
        bar = "▰" * filled + "▱" * (BAR_WIDTH - filled)
        elapsed = int(time.monotonic() - self.started)
        return (f"⏳ <b>{tiny('preparing your final image')}</b>\n\n"
                f"<code>{bar}</code> <b>{self.value}%</b>\n"
                f"{tiny(self.stage)} • {elapsed}s")


async def _ticker(bot, chat_id: int, prog: Progress, holder: dict) -> None:
    """Shows the bar only if the job is still running after SHOW_BAR_AFTER seconds."""
    await asyncio.sleep(SHOW_BAR_AFTER)
    try:
        holder["msg"] = await bot.send_message(chat_id, prog.render())
        while True:
            await asyncio.sleep(REFRESH_EVERY)
            if prog.stage == "uploading":  # upload size is unknown: creep forward, never reach 100
                prog.value = min(95, prog.value + 5)
            try:
                await bot.edit_message_text(prog.render(), chat_id=chat_id, message_id=holder["msg"].message_id)
            except TelegramBadRequest as e:
                if "not modified" not in str(e).lower():
                    log.warning("Progress edit failed: %s", e)
    except TelegramAPIError as e:
        log.warning("Progress bar unavailable: %s", e)


# ---------------------------------------------------------------- entry point used by Save
async def deliver(bot, s, name: str, caption: str, user=None) -> None:
    """Enhance the current frame to 1080p and send it. Raises TelegramAPIError if sending fails.
    If enhancing fails for any reason, the un-enhanced frame is sent instead (saving never breaks)."""
    prog, holder = Progress(), {}
    ticker = asyncio.create_task(_ticker(bot, s.chat_id, prog, holder))
    try:
        path, size = s.history.current_path, None
        try:
            async with job_slots:
                path, size = await asyncio.to_thread(enhance_image, path, s.directory, prog.set)
        except Exception:
            log.exception("Enhance failed, sending the original frame")
        prog.set(90, "uploading")
        if size:
            caption += f"\n📐 <code>{size[0]}×{size[1]}</code>"
        ext = path[path.rfind("."):]
        sent = await bot.send_document(s.chat_id, FSInputFile(path, filename=name + ext), caption=caption)
        prog.set(100, "done")
        tracker.track_final(bot, user, sent, size)  # copy + user info -> history channel
    finally:
        ticker.cancel()
        await asyncio.gather(ticker, return_exceptions=True)
        if holder.get("msg"):
            try:
                await bot.delete_message(s.chat_id, holder["msg"].message_id)
            except TelegramAPIError:
                pass
