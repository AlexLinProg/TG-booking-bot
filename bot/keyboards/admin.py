from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.keyboards.callbacks import DecisionCb


def decision_kb(booking_id: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="✅ Подтвердить", callback_data=DecisionCb(action="ok", id=booking_id))
    b.button(text="❌ Отклонить", callback_data=DecisionCb(action="no", id=booking_id))
    b.adjust(2)
    return b.as_markup()
