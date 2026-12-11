from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.catalog import Catalog, Direction
from bot.keyboards.callbacks import AdminCb, DecisionCb, FilterCb


def decision_kb(booking_id: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="✅ Подтвердить", callback_data=DecisionCb(action="ok", id=booking_id))
    b.button(text="❌ Отклонить", callback_data=DecisionCb(action="no", id=booking_id))
    b.adjust(2)
    return b.as_markup()


def admin_menu_kb(filter_label: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="Сегодня", callback_data=AdminCb(view="today"))
    b.button(text="Завтра", callback_data=AdminCb(view="tomorrow"))
    b.button(text="Неделя", callback_data=AdminCb(view="week"))
    b.button(text="⏳ Ожидают подтверждения", callback_data=AdminCb(view="pending"))
    b.button(text=f"Фильтр: {filter_label}", callback_data=AdminCb(view="filter"))
    b.adjust(3, 1, 1)
    return b.as_markup()


def back_to_menu_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="« Админка", callback_data=AdminCb(view="menu"))
    return b.as_markup()


def filter_dirs_kb(catalog: Catalog) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="Все направления", callback_data=FilterCb(done=True))
    for d in catalog.directions:
        b.button(text=d.title, callback_data=FilterCb(dir=d.id))
    b.adjust(1)
    return b.as_markup()


def filter_masters_kb(direction: Direction) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="Все мастера", callback_data=FilterCb(dir=direction.id, done=True))
    for m in direction.masters:
        b.button(text=m.name, callback_data=FilterCb(dir=direction.id, master=m.id, done=True))
    b.adjust(1)
    return b.as_markup()
