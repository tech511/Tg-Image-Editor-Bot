"""History channel: a copy of every finished image, with the user's details in the caption.
Called from plugin/enhance.py right after the final file is delivered. Never raises, never blocks saving."""
import asyncio
import html
import logging
from datetime import datetime, timezone

from aiogram.exceptions import TelegramAPIError

import config
from utils.tiny import tiny

log = logging.getLogger(__name__)
_tasks: set = set()  # keep references so background tasks are not garbage-collected


def _caption(user, size) -> str:
    name = html.escape(" ".join(filter(None, [user.first_name, user.last_name])) or "—")
    uname = f"@{html.escape(user.username)}" if user.username else "—"
    lines = [
        f"🖼 <b>{tiny('new final image')}</b>\n",
        f"👤 <b>{tiny('name')}:</b> <a href=\"tg://user?id={user.id}\">{name}</a>",
        f"🆔 <b>{tiny('id')}:</b> <code>{user.id}</code>",
        f"🔗 <b>{tiny('username')}:</b> {uname}",
        f"🌐 <b>{tiny('language')}:</b> {html.escape(user.language_code or '—')}",
        f"⭐ <b>{tiny('premium')}:</b> {tiny('yes' if user.is_premium else 'no')}",
    ]
    if size:
        lines.append(f"📐 <b>{tiny('size')}:</b> <code>{size[0]}×{size[1]}</code>")
    lines.append(f"🕒 {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC")
    return "\n".join(lines)


async def _send(bot, user, file_id: str, size) -> None:
    try:
        await bot.send_document(config.HISTORY_CHANNEL_ID, file_id, caption=_caption(user, size))
    except TelegramAPIError as e:
        log.warning("Could not post to history channel: %s", e)
    except Exception:
        log.exception("History tracking failed")


def track_final(bot, user, sent_message, size=None) -> None:
    """Fire-and-forget. Re-uses the file Telegram already stored (no second upload, no temp-file race)."""
    if not config.HISTORY_CHANNEL_ID or user is None or sent_message is None or not sent_message.document:
        return
    task = asyncio.create_task(_send(bot, user, sent_message.document.file_id, size))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
