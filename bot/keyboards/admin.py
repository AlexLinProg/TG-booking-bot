from datetime import date, datetime

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.catalog import Catalog, Direction
from bot.keyboards.callbacks import NOOP, AdminCb, CloseCb, DecisionCb, ExportCb, FilterCb
from bot.timeutil import fmt_day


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
    b.button(text="🔒 Закрыть / открыть время", callback_data=AdminCb(view="close"))
    b.button(text="📊 Выгрузка в Excel", callback_data=AdminCb(view="export"))
    b.adjust(3, 1, 1, 1, 1)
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


def close_masters_kb(catalog: Catalog) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for d in catalog.directions:
        for m in d.masters:
            b.button(text=f"{d.title}: {m.name}", callback_data=CloseCb(master=m.id))
    b.adjust(1)
    b.row(InlineKeyboardButton(text="« Админка", callback_data=AdminCb(view="menu").pack()))
    return b.as_markup()


def close_days_kb(master_id: str, days: list[tuple[date, bool]]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for day, working in days:
        if working:
            b.button(text=fmt_day(day), callback_data=CloseCb(master=master_id, d=day.strftime("%Y%m%d")))
        else:
            b.button(text=f"{fmt_day(day)} ✖", callback_data=NOOP)
    b.adjust(3)
    b.row(InlineKeyboardButton(text="« Мастера", callback_data=AdminCb(view="close").pack()))
    return b.as_markup()


def close_grid_kb(master_id: str, day: date, grid: list[tuple[datetime, str]]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    d = day.strftime("%Y%m%d")
    icons = {"free": "", "closed": "🔒 ", "booked": "📌 "}
    for t, state in grid:
        label = icons[state] + t.strftime("%H:%M")
        if state == "booked":
            b.button(text=label, callback_data=NOOP)
        else:
            b.button(text=label, callback_data=CloseCb(master=master_id, d=d, t=t.strftime("%H%M")))
    b.adjust(4)
    b.row(InlineKeyboardButton(text="🔒 Закрыть весь день",
                               callback_data=CloseCb(master=master_id, d=d, t="close").pack()),
          InlineKeyboardButton(text="🔓 Открыть весь день",
                               callback_data=CloseCb(master=master_id, d=d, t="open").pack()))
    b.row(InlineKeyboardButton(text="« Дни", callback_data=CloseCb(master=master_id).pack()))
    return b.as_markup()


def export_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="Сегодня", callback_data=ExportCb(period="today"))
    b.button(text="Ближайшие 7 дней", callback_data=ExportCb(period="week"))
    b.button(text="Этот месяц", callback_data=ExportCb(period="month"))
    b.button(text="Прошлый месяц", callback_data=ExportCb(period="prev_month"))
    b.button(text="Свой период", callback_data=ExportCb(period="custom"))
    b.adjust(2, 2, 1)
    b.row(InlineKeyboardButton(text="« Админка", callback_data=AdminCb(view="menu").pack()))
    return b.as_markup()
