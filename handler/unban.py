"""/unban <user id> (owner only)."""
import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject
from aiogram.types import Message
from pymongo.errors import PyMongoError

import config
from database import ban_user
from utils.tiny import tiny

log = logging.getLogger(__name__)
router = Router(name="unban")
router.message.filter(F.chat.type == "private", F.from_user.id == config.OWNER_ID)  # owner only


@router.message(Command("unban"))
async def cmd_unban(message: Message, command: CommandObject, bot: Bot):
    if not ban_user.ready():
        await message.reply(f"⚠️ {tiny('database is not connected.')}")
        return
    arg = (command.args or "").strip()
    if not arg.isdigit():
        await message.reply(f"ℹ️ <b>{tiny('usage')}:</b> <code>/unban user_id</code>")
        return
    uid = int(arg)
    try:
        if not await ban_user.get(uid):  # search the ban_user list first
            await message.reply(f"⚠️ {tiny('this user is not banned.')}")
            return
        await ban_user.unban(uid)
    except PyMongoError:
        log.exception("Unban failed")
        await message.reply(f"⚠️ {tiny('database error. please try again.')}")
        return
    try:
        await bot.send_message(uid, f"✅ <b>{tiny('you have been unbanned. welcome back!')}</b>\n"
                                    f"{tiny('send /start to begin.')}")
        notified = tiny("user was notified.")
    except TelegramAPIError:
        notified = tiny("could not notify the user.")
    await message.reply(f"✅ <b>{tiny('user unbanned')}</b>\n\n🆔 <code>{uid}</code>\nℹ️ {notified}")
