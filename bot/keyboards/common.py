from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

from bot import texts


def main_menu(is_admin: bool = False) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text=texts.BTN_BOOK), KeyboardButton(text=texts.BTN_MY)],
        [KeyboardButton(text=texts.BTN_PRICES), KeyboardButton(text=texts.BTN_ABOUT)],
    ]
    if is_admin:
        rows.append([KeyboardButton(text=texts.BTN_ADMIN)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def cancel_kb(*extra: str) -> ReplyKeyboardMarkup:
    rows = [[KeyboardButton(text=t)] for t in extra if t]
    rows.append([KeyboardButton(text=texts.BTN_CANCEL)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def phone_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="📱 Поделиться контактом", request_contact=True)],
        [KeyboardButton(text=texts.BTN_CANCEL)],
    ], resize_keyboard=True)
