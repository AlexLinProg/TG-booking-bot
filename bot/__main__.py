import asyncio
import contextlib
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.utils.token import TokenValidationError
from pydantic import ValidationError

from bot.catalog import load_catalog
from bot.config import ConfigError, Settings, check_settings
from bot.db import init_db, make_engine, make_sessionmaker
from bot.handlers import admin, booking, common, my
from bot.services.booking import BookingService
from bot.services.reminders import reminder_loop

log = logging.getLogger("bot")


async def run(settings: Settings) -> None:
    try:
        catalog = load_catalog(settings.catalog_path)
    except FileNotFoundError:
        raise ConfigError(f"Не найден файл с услугами: {settings.catalog_path}")
    except ValidationError as e:
        raise ConfigError(f"Ошибка в {settings.catalog_path}:\n{e}")

    try:
        bot = Bot(settings.bot_token.strip(), default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    except TokenValidationError:
        raise ConfigError("BOT_TOKEN выглядит неправильно, проверьте, что скопировали его целиком")

    engine = make_engine(settings.database_url)
    await init_db(engine)
    sessionmaker = make_sessionmaker(engine)
    svc = BookingService(sessionmaker, catalog, settings.tz)
    dp = Dispatcher()
    # эти объекты aiogram сам подставит в хендлеры по имени аргумента
    dp["settings"] = settings
    dp["catalog"] = catalog
    dp["svc"] = svc
    dp.include_routers(common.router, admin.router, booking.router, my.router, common.fallback_router)

    reminders = asyncio.create_task(reminder_loop(bot, sessionmaker, catalog, settings.tz))
    try:
        log.info("бот запущен, направлений: %s, админов: %s", len(catalog.directions), len(settings.admin_ids))
        await dp.start_polling(bot)
    except TelegramUnauthorizedError:
        raise ConfigError("Telegram не принял BOT_TOKEN, похоже токен неверный или отозван")
    finally:
        reminders.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await reminders
        await bot.session.close()
        await engine.dispose()


def main() -> None:
    settings = Settings()
    logging.basicConfig(level=settings.log_level.upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        check_settings(settings)
        asyncio.run(run(settings))
    except ConfigError as e:
        log.error("%s", e)
        sys.exit(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
