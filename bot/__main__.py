import asyncio
import logging
import os
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from dotenv import load_dotenv

from bot.catalog import load_catalog
from bot.handlers import booking, common


async def main() -> None:
    load_dotenv()
    bot = Bot(os.environ["BOT_TOKEN"], default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp["tz"] = ZoneInfo(os.getenv("TZ", "Europe/Moscow"))
    dp["catalog"] = load_catalog(os.getenv("CATALOG_PATH", "config/business.yaml"))
    dp.include_routers(common.router, booking.router)
    await dp.start_polling(bot)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
