from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from bot.catalog import Catalog
from bot.db import init_db, make_engine, make_sessionmaker
from bot.services.booking import BookingService

TZ = ZoneInfo("Europe/Moscow")
# понедельник, 9 утра
NOW = datetime(2030, 1, 7, 9, 0, tzinfo=TZ)
# тестовый номер клиента
PHONE = "+7" + "9991234567"

CATALOG = {
    "business_name": "Тест",
    "rules": {"slot_step": 30, "days_ahead": 14, "change_hours": 3},
    "directions": [
        {
            "id": "barber", "title": "Барбершоп",
            "services": [
                {"id": "cut", "title": "Стрижка", "price": 1500, "duration": 60},
                {"id": "beard", "title": "Борода", "price": 900, "duration": 30},
                {"id": "long", "title": "Долгая", "price": 3000, "duration": 90},
            ],
            "masters": [
                {"id": "a", "name": "Артём", "break": "13:00-14:00",
                 "schedule": {"mon": "10:00-18:00", "tue": "10:00-18:00", "wed": "10:00-18:00",
                              "thu": "10:00-18:00", "fri": "10:00-18:00"}},
                {"id": "b", "name": "Борис", "schedule": {"mon": "12:00-20:00", "sat": "10:00-16:00"}},
            ],
        },
        {
            "id": "auto", "title": "Автосервис", "auto_confirm": True,
            "form": [{"key": "car", "label": "Марка и модель"},
                     {"key": "year", "label": "Год", "pattern": r"(19|20)\d{2}", "hint": "Например 2016"}],
            "services": [{"id": "oil", "title": "Масло", "price": 1200, "duration": 30,
                          "form": [{"key": "note", "label": "Что ещё", "required": False}]}],
            "masters": [{"id": "s", "name": "Сергей", "schedule": {"mon": "09:00-19:00"}}],
        },
    ],
}


@pytest.fixture
def catalog() -> Catalog:
    return Catalog.model_validate(CATALOG)


@pytest.fixture
async def svc(tmp_path, catalog):
    engine = make_engine(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    await init_db(engine)
    service = BookingService(make_sessionmaker(engine), catalog, TZ)
    service.now = lambda: NOW
    yield service
    await engine.dispose()


@pytest.fixture(autouse=True)
def detach_routers():
    # роутеры модульные и цепляются к диспетчеру один раз, в тестах диспетчер создаётся заново
    yield
    from bot.handlers import admin, booking, common, my
    for r in (common.router, admin.router, booking.router, my.router, common.fallback_router):
        r._parent_router = None
