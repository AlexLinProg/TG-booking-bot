from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.catalog import Catalog
from bot.db import Booking
from bot.keyboards.callbacks import MyCb
from bot.texts import STATUS_ICONS
from bot.timeutil import from_db


def my_list_kb(bookings: list[Booking], catalog: Catalog, tz) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for x in bookings:
        direction = catalog.direction(x.direction_id)
        service = direction.service(x.service_id) if direction else None
        when = from_db(x.start_at, tz).strftime("%d.%m %H:%M")
        title = service.title if service else x.service_id
        b.button(text=f"{STATUS_ICONS.get(x.status, '')} {when} · {title}", callback_data=MyCb(action="open", id=x.id))
    b.adjust(1)
    return b.as_markup()


def my_booking_kb(booking_id: int, can_change: bool) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    if can_change:
        b.button(text="Перенести", callback_data=MyCb(action="move", id=booking_id))
        b.button(text="Отменить запись", callback_data=MyCb(action="cancel", id=booking_id))
    b.button(text="« К списку", callback_data=MyCb(action="list"))
    b.adjust(2, 1)
    return b.as_markup()


def cancel_confirm_kb(booking_id: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="Да, отменить", callback_data=MyCb(action="cancel_yes", id=booking_id))
    b.button(text="Нет", callback_data=MyCb(action="open", id=booking_id))
    b.adjust(2)
    return b.as_markup()
