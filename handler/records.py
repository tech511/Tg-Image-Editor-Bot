"""/records (owner only): registered users, 5 per page, with next / previous / banned / close."""
import html
import logging
import math

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton as Btn, InlineKeyboardMarkup, Message
from pymongo.errors import PyMongoError

import config
from database import ban_user, user_info
from utils.tiny import tiny

log = logging.getLogger(__name__)
router = Router(name="records")
router.message.filter(F.chat.type == "private", F.from_user.id == config.OWNER_ID)  # owner only
router.callback_query.filter(F.from_user.id == config.OWNER_ID)

PER_PAGE = 5


def _name(d: dict) -> str:
    return html.escape(" ".join(filter(None, [d.get("first_name"), d.get("last_name")])) or "—")


def _date(d, key) -> str:
    v = d.get(key)
    return f"{v:%Y-%m-%d %H:%M} UTC" if v else "—"


def _entry(n: int, d: dict, banned: bool) -> str:
    user = f"@{html.escape(d['username'])}" if d.get("username") else "—"
    lines = [f"<b>{n}.</b> {_name(d)}", f"🆔 <code>{d['user_id']}</code> • 🔗 {user}"]
    if banned:
        lines.append(f"📝 {tiny('reason')}: {d.get('reason') or '—'}")
        lines.append(f"📅 {_date(d, 'banned_at')}")
    else:
        lines.append(f"🌐 {html.escape(d.get('language_code') or '—')} • ⭐ {tiny('yes' if d.get('is_premium') else 'no')}")
        lines.append(f"📅 {_date(d, 'registered_at')}")
        bio = (d.get("bio") or "").strip()
        if bio:
            lines.append(f"💬 {html.escape(bio[:60])}{'…' if len(bio) > 60 else ''}")
    return "\n".join(lines)


def _kb(view: str, page: int, show_banned: bool) -> InlineKeyboardMarkup:
    rows = [[  # previous (left) and next (right) always share one row
        Btn(text="◀️ " + tiny("previous"), callback_data=f"rc:{view}:{page - 1}"),
        Btn(text=tiny("next") + " ▶️", callback_data=f"rc:{view}:{page + 1}"),
    ]]
    second = []
    if view == "u" and show_banned:  # the banned button only exists when someone is banned
        second.append(Btn(text="🚫 " + tiny("banned"), callback_data="rc:b:0"))
    if view == "b":
        second.append(Btn(text="👥 " + tiny("users"), callback_data="rc:u:0"))
    second.append(Btn(text="❌ " + tiny("close"), callback_data="rc:x"))
    rows.append(second)
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _render(view: str, page: int):
    """Returns (text, keyboard, page) or raises PyMongoError. Page is clamped; falls back to users view."""
    banned_total = await ban_user.count() if ban_user.ready() else 0
    if view == "b" and banned_total == 0:
        view = "u"
    total = banned_total if view == "b" else await user_info.count_users()
    pages = max(1, math.ceil(total / PER_PAGE))
    page = max(0, min(pages - 1, page))
    if view == "b":
        docs = await ban_user.list_banned(page * PER_PAGE, PER_PAGE)
        title = f"🚫 <b>{tiny('banned users')}</b>"
    else:
        docs = await user_info.list_users(page * PER_PAGE, PER_PAGE)
        title = f"👥 <b>{tiny('user records')}</b>"
    body = "\n\n".join(_entry(page * PER_PAGE + i + 1, d, view == "b") for i, d in enumerate(docs)) \
        or tiny("nothing to show yet.")
    text = f"{title}\n{tiny('total')}: <b>{total}</b> • {tiny('page')} {page + 1}/{pages}\n\n{body}"
    return text, _kb(view, page, banned_total > 0), view, page, pages


@router.message(Command("records"))
async def cmd_records(message: Message):
    if not user_info.ready():
        await message.reply(f"⚠️ {tiny('database is not connected.')}")
        return
    try:
        text, kb, *_ = await _render("u", 0)
    except PyMongoError:
        log.exception("Records failed")
        await message.reply(f"⚠️ {tiny('database error. please try again.')}")
        return
    await message.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("rc:"))
async def on_records(cb: CallbackQuery):
    parts = cb.data.split(":")
    if cb.message is None:
        await cb.answer()
        return
    if parts[1] == "x":
        await cb.answer()
        try:
            await cb.message.delete()
        except TelegramAPIError:
            pass
        return
    try:
        view, page = parts[1], int(parts[2])
        if view not in ("u", "b"):
            raise ValueError
    except (IndexError, ValueError):
        await cb.answer()
        return
    try:
        text, kb, view_now, page_now, pages = await _render(view, page)
    except PyMongoError:
        log.exception("Records failed")
        await cb.answer(tiny("database error. please try again."), show_alert=True)
        return
    if view_now == view and page != page_now:  # tried to go past the first / last page
        await cb.answer(tiny("this is the first page." if page < 0 else "this is the last page."))
        return
    await cb.answer()
    try:
        await cb.message.edit_text(text, reply_markup=kb)
    except TelegramBadRequest as e:
        if "not modified" not in str(e).lower():
            log.warning("Records edit failed: %s", e)
    except TelegramAPIError as e:
        log.warning("Records edit failed: %s", e)
