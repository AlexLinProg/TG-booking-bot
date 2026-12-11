import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from bot.catalog import load_catalog
from bot.config import Settings
from bot.db import init_db, make_engine, make_sessionmaker
from bot.handlers import admin, booking, common, my
from bot.services.booking import BookingService

log = logging.getLogger("bot")


async def run(settings: Settings) -> None:
    catalog = load_catalog(settings.catalog_path)
    engine = make_engine(settings.database_url)
    await init_db(engine)

    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    # эти объекты aiogram сам подставит в хендлеры по имени аргумента
    dp["settings"] = settings
    dp["catalog"] = catalog
    dp["svc"] = BookingService(make_sessionmaker(engine), catalog, settings.tz)
    dp.include_routers(common.router, admin.router, booking.router, my.router)
    try:
        log.info("бот запущен")
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
        await engine.dispose()


def main() -> None:
    settings = Settings()
    logging.basicConfig(level=settings.log_level.upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(run(settings))


if __name__ == "__main__":
    main()
