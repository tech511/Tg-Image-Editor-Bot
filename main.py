
"""TG Image Lab entry point."""
import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiohttp import web

import config
from database import ban_user, user_info
from handler import ban, broadcast, records, start, unban
from plugin import choice
from plugin.session import sessions
from utils import temp_manager

log = logging.getLogger("tg-image-lab")


async def _health_home(request: web.Request) -> web.Response:
    """Basic Render/UptimeRobot health-check endpoint."""
    return web.Response(text="TG Image Lab is running!", status=200)


async def _health_status(request: web.Request) -> web.Response:
    """Machine-readable health-check endpoint."""
    return web.json_response({"status": "ok"}, status=200)


async def _start_health_server() -> web.AppRunner:
    """Start the HTTP server required by Render Web Services."""
    app = web.Application()
    app.router.add_get("/", _health_home)
    app.router.add_get("/health", _health_status)

    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(app_runner := runner, "0.0.0.0", config.PORT)
    await site.start()

    log.info("Health server listening on port %s.", config.PORT)
    return runner


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not config.BOT_TOKEN:
        raise SystemExit("BOT_TOKEN is missing. Set it in .env or your Render environment.")

    bot = Bot(
        token=config.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.message.outer_middleware(ban.BanMiddleware())
    dp.callback_query.outer_middleware(ban.BanMiddleware())

    for r in (ban.router, unban.router, records.router, broadcast.router):
        dp.include_router(r)

    dp.include_router(choice.router)
    dp.include_router(start.router)

    temp_manager.cleanup_all()
    await user_info.init()
    await ban_user.init()
    sessions.start(bot)

    runner = await _start_health_server()

    try:
        await bot.delete_webhook(drop_pending_updates=True)
        log.info("Bot started.")
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await sessions.stop()
        await user_info.close()
        await runner.cleanup()
        await bot.session.close()
        log.info("Bot stopped.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
