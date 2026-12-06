from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.keyboards.callbacks import AdminCb, DecisionCb


def decision_kb(booking_id: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="✅ Подтвердить", callback_data=DecisionCb(action="ok", id=booking_id))
    b.button(text="❌ Отклонить", callback_data=DecisionCb(action="no", id=booking_id))
    b.adjust(2)
    return b.as_markup()


def admin_menu_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="Сегодня", callback_data=AdminCb(view="today"))
    b.button(text="Завтра", callback_data=AdminCb(view="tomorrow"))
    b.button(text="Неделя", callback_data=AdminCb(view="week"))
    b.button(text="⏳ Ожидают подтверждения", callback_data=AdminCb(view="pending"))
    b.adjust(3, 1)
    return b.as_markup()


def back_to_menu_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="« Админка", callback_data=AdminCb(view="menu"))
    return b.as_markup()
