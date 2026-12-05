import asyncio
import logging
import os
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from dotenv import load_dotenv

from bot.catalog import load_catalog
from bot.db import init_db, make_engine, make_sessionmaker
from bot.handlers import booking, common
from bot.services.booking import BookingService


async def main() -> None:
    load_dotenv()
    catalog = load_catalog(os.getenv("CATALOG_PATH", "config/business.yaml"))
    tz = ZoneInfo(os.getenv("TZ", "Europe/Moscow"))
    engine = make_engine(os.getenv("DATABASE_URL", "sqlite+aiosqlite:///data/bot.db"))
    await init_db(engine)

    bot = Bot(os.environ["BOT_TOKEN"], default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp["catalog"] = catalog
    dp["svc"] = BookingService(make_sessionmaker(engine), catalog, tz)
    dp.include_routers(common.router, booking.router)
    try:
        await dp.start_polling(bot)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
