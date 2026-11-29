"""/broadcast (owner only): reply to any post with /broadcast to send a copy to every user.
Copies carry no 'forwarded from' header; link buttons are kept. Live progress bar, then a summary."""
import asyncio
import logging
import time

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton as Btn, InlineKeyboardMarkup, Message
from pymongo.errors import PyMongoError

import config
from database import user_info
from utils.tiny import tiny

log = logging.getLogger(__name__)
router = Router(name="broadcast")
router.message.filter(F.chat.type == "private", F.from_user.id == config.OWNER_ID)  # owner only
router.callback_query.filter(F.from_user.id == config.OWNER_ID)

BATCH = 20            # messages sent in parallel; one batch per second stays under Telegram's flood limit
REFRESH_EVERY = 2.0   # progress bar refresh
BAR_WIDTH = 10
_UNCOPYABLE = ("can't be copied", "message to copy not found", "message can't be copied")
_running = asyncio.Lock()
_cancel = asyncio.Event()


class _Uncopyable(Exception):
    pass


def _clean_markup(markup):
    """Keep only link buttons: buttons with callback data would point at this bot's handlers."""
    if not markup:
        return None
    rows = [[b for b in row if getattr(b, "url", None)] for row in markup.inline_keyboard]
    rows = [r for r in rows if r]
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


def _cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[Btn(text="🛑 " + tiny("cancel"), callback_data="bc:cancel")]])


def _progress(done: int, total: int, ok: int, fail: int, started: float) -> str:
    pct = int(100 * done / total) if total else 100
    bar = "▰" * (BAR_WIDTH * pct // 100) + "▱" * (BAR_WIDTH - BAR_WIDTH * pct // 100)
    return (f"📣 <b>{tiny('broadcasting...')}</b>\n\n<code>{bar}</code> <b>{pct}%</b>\n"
            f"✅ {ok} • ❌ {fail} • {done}/{total}\n⏱ {int(time.monotonic() - started)}s")


async def _send_one(bot: Bot, uid: int, src: Message, markup) -> bool:
    for attempt in (1, 2):
        try:
            await bot.copy_message(uid, src.chat.id, src.message_id, reply_markup=markup)
            return True
        except TelegramRetryAfter as e:
            if attempt == 2:
                return False
            await asyncio.sleep(e.retry_after + 1)
        except TelegramForbiddenError:
            return False  # user blocked the bot
        except TelegramBadRequest as e:
            if any(p in str(e).lower() for p in _UNCOPYABLE):
                raise _Uncopyable(str(e))
            return False
        except TelegramAPIError:
            return False
        except Exception:
            log.exception("Broadcast send failed")
            return False
    return False


async def _ticker(status: Message, stats: dict, total: int, started: float):
    while True:
        await asyncio.sleep(REFRESH_EVERY)
        done = stats["ok"] + stats["fail"]
        try:
            await status.edit_text(_progress(done, total, stats["ok"], stats["fail"], started), reply_markup=_cancel_kb())
        except TelegramBadRequest:
            pass  # message not modified
        except TelegramAPIError as e:
            log.warning("Progress edit failed: %s", e)


@router.message(Command("broadcast"))
async def cmd_broadcast(message: Message, bot: Bot):
    src = message.reply_to_message
    if src is None:
        await message.reply(f"ℹ️ <b>{tiny('usage')}:</b> {tiny('reply to the post you want to send with')} <code>/broadcast</code>")
        return
    if not user_info.ready():
        await message.reply(f"⚠️ {tiny('database is not connected.')}")
        return
    if _running.locked():
        await message.reply(f"⚠️ {tiny('a broadcast is already running.')}")
        return
    async with _running:
        _cancel.clear()
        try:
            total = await user_info.count_users()
        except PyMongoError:
            log.exception("Broadcast count failed")
            await message.reply(f"⚠️ {tiny('database error. please try again.')}")
            return
        if total == 0:
            await message.reply(f"⚠️ {tiny('there are no users to broadcast to.')}")
            return
        markup = _clean_markup(src.reply_markup)
        started = time.monotonic()
        stats = {"ok": 0, "fail": 0}
        status = await message.reply(_progress(0, total, 0, 0, started), reply_markup=_cancel_kb())
        ticker = asyncio.create_task(_ticker(status, stats, total, started))
        error = None
        try:
            batch = []

            async def flush():
                t0 = time.monotonic()
                results = await asyncio.gather(*(_send_one(bot, u, src, markup) for u in batch), return_exceptions=True)
                for r in results:
                    if isinstance(r, _Uncopyable):
                        raise r
                    stats["ok" if r is True else "fail"] += 1
                batch.clear()
                await asyncio.sleep(max(0.0, 1.0 - (time.monotonic() - t0)))

            async for uid in user_info.iter_user_ids():
                if _cancel.is_set():
                    break
                batch.append(uid)
                if len(batch) >= BATCH:
                    await flush()
            if batch and not _cancel.is_set():
                await flush()
        except _Uncopyable:
            error = tiny("telegram cannot copy this kind of message.")
        except PyMongoError:
            log.exception("Broadcast database error")
            error = tiny("database error while reading users.")
        except Exception:
            log.exception("Broadcast crashed")
            error = tiny("unexpected error.")
        finally:
            ticker.cancel()
            await asyncio.gather(ticker, return_exceptions=True)

        done = stats["ok"] + stats["fail"]
        head = (f"⚠️ <b>{tiny('broadcast stopped')}</b>\n{error}" if error
                else f"🛑 <b>{tiny('broadcast cancelled')}</b>" if _cancel.is_set()
                else f"✅ <b>{tiny('broadcast completed!')}</b>")
        summary = (f"{head}\n\n📊 {tiny('total users')}: <b>{total}</b>\n"
                   f"✅ {tiny('received')}: <b>{stats['ok']}</b>\n"
                   f"❌ {tiny('not received / failed')}: <b>{stats['fail']}</b>\n"
                   f"⏳ {tiny('not attempted')}: <b>{max(0, total - done)}</b>\n"
                   f"⏱ {int(time.monotonic() - started)}s")
        try:
            await status.edit_text(summary, reply_markup=None)
        except TelegramAPIError:
            await message.answer(summary)


@router.callback_query(F.data == "bc:cancel")
async def on_cancel(cb: CallbackQuery):
    if _running.locked():
        _cancel.set()
        await cb.answer(tiny("cancelling..."))
    else:
        await cb.answer(tiny("no broadcast is running."), show_alert=True)
