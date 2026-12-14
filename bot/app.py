from aiogram import Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from bot.catalog import Catalog
from bot.config import Settings
from bot.handlers import admin, booking, common, my
from bot.services.booking import BookingService


def build_dispatcher(settings: Settings, catalog: Catalog, svc: BookingService) -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    # эти объекты aiogram сам подставит в хендлеры по имени аргумента
    dp["settings"] = settings
    dp["catalog"] = catalog
    dp["svc"] = svc
    dp.include_routers(common.router, admin.router, booking.router, my.router, common.fallback_router)
    return dp
