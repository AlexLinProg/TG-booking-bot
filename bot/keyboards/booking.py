from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.catalog import Catalog, Direction
from bot.keyboards.callbacks import NOOP, BackCb, DayCb, DirCb, MasterCb, SummaryCb, SvcCb, TimeCb
from bot.services.booking import DayInfo
from bot.services.slots import Slot
from bot.texts import duration, price
from bot.timeutil import fmt_day


def _back(builder: InlineKeyboardBuilder, to: str, text: str = "« Назад") -> None:
    builder.row(InlineKeyboardButton(text=text, callback_data=BackCb(to=to).pack()))


def directions_kb(catalog: Catalog) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for d in catalog.directions:
        b.button(text=d.title, callback_data=DirCb(id=d.id))
    b.adjust(1)
    return b.as_markup()


def services_kb(direction: Direction, can_go_back: bool) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for s in direction.services:
        b.button(text=f"{s.title} · {price(s.price)} · {duration(s.duration)}", callback_data=SvcCb(id=s.id))
    b.adjust(1)
    if can_go_back:
        _back(b, "dirs")
    return b.as_markup()


def masters_kb(direction: Direction) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="Любой свободный мастер", callback_data=MasterCb(id="any"))
    for m in direction.masters:
        b.button(text=m.name, callback_data=MasterCb(id=m.id))
    b.adjust(1)
    _back(b, "services")
    return b.as_markup()


def days_kb(days: list[DayInfo], back_to: str = "masters") -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for info in days:
        label = fmt_day(info.day)
        if info.state == "free":
            b.button(text=label, callback_data=DayCb(d=info.day.strftime("%Y%m%d")))
        else:
            b.button(text=f"{label} ✖", callback_data=NOOP)
    b.adjust(3)
    _back(b, back_to)
    return b.as_markup()


def times_kb(slots: list[Slot]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for s in slots:
        label = s.start.strftime("%H:%M")
        if s.free:
            b.button(text=label, callback_data=TimeCb(t=s.start.strftime("%H%M")))
        else:
            # занятое видно, но нажать нельзя
            b.button(text=f"✖ {label}", callback_data=NOOP)
    b.adjust(4)
    _back(b, "days")
    return b.as_markup()


def summary_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="✅ Записаться", callback_data=SummaryCb(action="ok"))
    b.button(text="✏️ Изменить", callback_data=SummaryCb(action="edit"))
    b.button(text="Отмена", callback_data=SummaryCb(action="cancel"))
    b.adjust(1, 2)
    return b.as_markup()


def edit_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="Дату и время", callback_data=SummaryCb(action="time"))
    b.button(text="Имя, телефон и анкету", callback_data=SummaryCb(action="form"))
    b.button(text="« Назад", callback_data=SummaryCb(action="show"))
    b.adjust(1)
    return b.as_markup()


def move_confirm_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="✅ Перенести", callback_data=SummaryCb(action="move"))
    b.button(text="Выбрать другое время", callback_data=BackCb(to="days"))
    b.button(text="Отмена", callback_data=SummaryCb(action="cancel"))
    b.adjust(1)
    return b.as_markup()
