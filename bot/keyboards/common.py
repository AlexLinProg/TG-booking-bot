from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

from bot import texts


def main_menu() -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text=texts.BTN_BOOK), KeyboardButton(text=texts.BTN_MY)],
        [KeyboardButton(text=texts.BTN_PRICES), KeyboardButton(text=texts.BTN_ABOUT)],
    ]
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)
