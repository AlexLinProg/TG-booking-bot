from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.catalog import Catalog
from bot.keyboards.callbacks import BackCb, MasterCb, SvcCb
from bot.texts import duration, price


def _back(builder: InlineKeyboardBuilder, to: str, text: str = "« Назад") -> None:
    builder.row(InlineKeyboardButton(text=text, callback_data=BackCb(to=to).pack()))


def services_kb(catalog: Catalog) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for s in catalog.services:
        b.button(text=f"{s.title} · {price(s.price)} · {duration(s.duration)}", callback_data=SvcCb(id=s.id))
    b.adjust(1)
    return b.as_markup()


def masters_kb(catalog: Catalog) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for m in catalog.masters:
        b.button(text=m.name, callback_data=MasterCb(id=m.id))
    b.adjust(1)
    _back(b, "services")
    return b.as_markup()
