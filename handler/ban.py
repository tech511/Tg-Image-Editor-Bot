"""/ban <user id> [reason] (owner only) + the middleware that keeps banned users out of the bot."""
import html
import logging
import time

from aiogram import BaseMiddleware, Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message
from pymongo.errors import PyMongoError

import config
from database import ban_user, user_info
from plugin.session import sessions
from utils.tiny import tiny

log = logging.getLogger(__name__)
router = Router(name="ban")
router.message.filter(F.chat.type == "private", F.from_user.id == config.OWNER_ID)  # owner only

MAX_REASON = 200
_notified: dict = {}  # user_id -> last time we told a banned user (anti-spam)


def _usage() -> str:
    return f"ℹ️ <b>{tiny('usage')}:</b> <code>/ban user_id [reason]</code>"


@router.message(Command("ban"))
async def cmd_ban(message: Message, command: CommandObject, bot: Bot):
    if not ban_user.ready():
        await message.reply(f"⚠️ {tiny('database is not connected.')}")
        return
    parts = (command.args or "").split(maxsplit=1)
    if not parts or not parts[0].isdigit():
        await message.reply(_usage())
        return
    uid = int(parts[0])
    reason = html.escape(parts[1].strip()[:MAX_REASON]) if len(parts) > 1 and parts[1].strip() else tiny("no reason provided")
    if uid in (config.OWNER_ID, bot.id):
        await message.reply(f"⚠️ {tiny('you cannot ban the owner or the bot.')}")
        return
    try:
        if await ban_user.get(uid):  # already in the ban_user list?
            await message.reply(f"⚠️ {tiny('this user is already banned.')}")
            return
        info = await user_info.get_user(uid)  # recognise the user from the normal list
        if not await ban_user.ban(uid, reason, message.from_user.id, info):
            await message.reply(f"⚠️ {tiny('this user is already banned.')}")
            return
        if info:
            try:
                await user_info.delete_user(uid)  # separate banned users from the normal list
            except PyMongoError:
                log.exception("Could not remove banned user from user_info")
    except PyMongoError:
        log.exception("Ban failed")
        await message.reply(f"⚠️ {tiny('database error. please try again.')}")
        return

    try:
        await sessions.close(uid)  # drop any active editing session
    except Exception:
        log.exception("Could not close the banned user's session")
    try:
        await bot.send_message(uid, f"🚫 <b>{tiny('you have been banned from this bot.')}</b>\n\n"
                                    f"{tiny('reason')}: {reason}")
        notified = tiny("user was notified.")
    except TelegramAPIError:
        notified = tiny("could not notify the user.")
    name = html.escape(" ".join(filter(None, [(info or {}).get("first_name"), (info or {}).get("last_name")])) or "—")
    await message.reply(f"✅ <b>{tiny('user banned')}</b>\n\n"
                        f"🆔 <code>{uid}</code> • {name}\n"
                        f"📝 {tiny('reason')}: {reason}\n"
                        f"ℹ️ {notified}")


class BanMiddleware(BaseMiddleware):
    """Register on dp.message and dp.callback_query: banned users get a notice and nothing else runs."""

    async def __call__(self, handler, event, data):
        user = data.get("event_from_user")
        if user and user.id != config.OWNER_ID and ban_user.is_banned(user.id):
            try:
                if isinstance(event, CallbackQuery):
                    await event.answer(tiny("you are banned from this bot."), show_alert=True)
                elif isinstance(event, Message) and time.monotonic() - _notified.get(user.id, 0) > 60:
                    _notified[user.id] = time.monotonic()
                    await event.answer(f"🚫 <b>{tiny('you are banned from this bot.')}</b>\n"
                                       f"{tiny('reason')}: {ban_user.reason_of(user.id) or '—'}")
            except TelegramAPIError:
                pass
            return None
        return await handler(event, data)
